"""export_reports.py against a fake API client. No app, model or corpus."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from unittest.mock import patch

from data.gold.export_reports import ExportError, export, export_case, summarize


class Response:
    def __init__(self, body, status=200):
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self):
        return self._body


def result(aid, applicability='SPECIFIC', groups=(), level=None):
    changes = [dict(aspects=[dict(field_group=g) for g in groups])] if groups else []
    return dict(amendment=dict(amendment_id=aid, applicability=applicability),
                semantic_diff=dict(changes=changes) if groups else None,
                scoring=[dict(significance=level)] if level else None)


class Client:
    def __init__(self, targets, report=None, error=None):
        self.targets, self.report, self.error, self.calls = targets, report, error, []

    def post(self, url, files):
        self.calls.append(url)
        if url == '/api/demo/analyses':
            return Response(dict(analysis_id='a1', targets=[dict(document_number=n) for n in self.targets]))
        number = url.split('/targets/', 1)[1]
        row = dict(document_number=number, report=self.report, error=self.error)
        return Response(dict(targets=[row]))


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        for role in ('s', 'v1'):
            (self.folder/f'{role}.docx').write_bytes(role.encode())

    def tearDown(self):
        self.tmp.cleanup()

    def test_compares_only_the_reviewed_target(self):
        report = dict(results=[result('a', groups=['TIME_QUANTITY'], level='HIGH'), result('b')])
        client = Client(['01/2020/NĐ-CP', '32/2002/NĐ-CP'], report)
        exported, target = export_case(client, self.folder, '32/2002/NĐ-CP')
        self.assertEqual(target, '32/2002/NĐ-CP')
        self.assertEqual(client.calls[-1], '/api/demo/analyses/a1/targets/32/2002/NĐ-CP')
        self.assertEqual(summarize(exported, target),
                         dict(results=2, with_semantic_group=1, with_significance=1))

    def test_other_document_results_are_not_counted(self):
        report = dict(results=[result('a'), result('b', applicability='OTHER_DOCUMENT', groups=['X'])])
        exported, target = export_case(Client(['32/2002/NĐ-CP'], report), self.folder, '32/2002/NĐ-CP')
        self.assertEqual(summarize(exported, target)['results'], 1)
        self.assertEqual(summarize(exported, target)['with_semantic_group'], 0)

    def test_refuses_when_s_does_not_name_the_reviewed_v1(self):
        with self.assertRaisesRegex(ExportError, 'found: 01/2020/NĐ-CP'):
            export_case(Client(['01/2020/NĐ-CP']), self.folder, '32/2002/NĐ-CP')

    def test_reports_why_the_app_refused_the_comparison(self):
        client = Client(['32/2002/NĐ-CP'], None, dict(code='V1_IDENTITY_MISMATCH', message='no number'))
        with self.assertRaisesRegex(ExportError, 'V1_IDENTITY_MISMATCH no number'):
            export_case(client, self.folder, '32/2002/NĐ-CP')

    def export_one(self, **kw):
        """Run export() for one case that already has an older report."""
        out = self.folder/'out'
        out.mkdir(exist_ok=True)
        (out/'case_901.json').write_text('"old"')
        rows = {'case_901': [dict(document_id='v1', document_number='32/2002/NĐ-CP')]}
        with patch('data.gold.export_reports.load_groups', return_value=rows), \
                patch('data.gold.export_reports.readiness', return_value=dict(reviewed_case_ids=['case_901'])), \
                patch('data.gold.export_reports.export_case', **kw):
            summary = export(self.folder, out, None)
        return summary['case_901'], {p.name for p in out.iterdir()}

    def exported(self, *codes):
        report = dict(results=[result('a')], warnings=[dict(code=c) for c in codes])
        return dict(targets=[dict(document_number='V', report=report)]), 'V'

    def test_failed_rerun_sets_the_older_report_aside(self):
        row, files = self.export_one(side_effect=ExportError('refused'))
        self.assertEqual(row, dict(status='FAILED', reason='refused', previous_report='case_901.previous.json'))
        self.assertEqual(files, {'case_901.previous.json'})

    def test_provider_outage_is_never_left_where_it_can_be_scored(self):
        row, files = self.export_one(return_value=self.exported('LLM_ACCESS_DENIED', 'LLM_ACCESS_DENIED'))
        self.assertEqual((row['status'], row['model_errors']), ('INCOMPLETE', {'LLM_ACCESS_DENIED': 2}))
        self.assertEqual(files, {'case_901.previous.json', 'case_901.incomplete.json'})

    def test_a_timeout_is_counted_and_still_scored(self):
        row, files = self.export_one(return_value=self.exported('LLM_TIMEOUT', 'LLM_LIVE_RESULT'))
        self.assertEqual((row['status'], row['model_errors']), ('EXPORTED', {'LLM_TIMEOUT': 1}))
        self.assertEqual(files, {'case_901.json'})

    def test_http_failure_is_an_export_error(self):
        class Broken(Client):
            def post(self, url, files):
                return Response('boom', 500)
        with self.assertRaisesRegex(ExportError, 'HTTP 500'):
            export_case(Broken([]), self.folder, '32/2002/NĐ-CP')


if __name__ == '__main__':
    unittest.main()
