"""S reports keep target failures and source bindings scoped to one analysis."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient

from backend.app.document_processing.target_lookup import Candidate
from backend.shared_demo import ROOT, create_app
from test.demo_suite.test_web_demo import docx


class SAnalysisTests(unittest.TestCase):
    def test_real_two_target_run_keeps_result_after_failed_retry(self):
        raw = ROOT / 'data/raw/case_10'
        corpus = ROOT / 'data/legal-dataset-study/data/lightrag'
        source = raw / '08_2014_TT-BTP.docx'
        paths = [raw / '05_2011_TT-BTP.docx', corpus / '22_2010_TT-BTP-25860.docx']
        entries = [
            Candidate(number, path, sha256(path.read_bytes()).hexdigest(), '', date,
                      'test catalog', 'Historical version unverified', issuing_body='Bộ Tư pháp')
            for number, path, date in zip(
                ('05/2011/TT-BTP', '22/2010/TT-BTP'), paths, ('16/02/2011', '06/12/2010'))
        ]

        def file(path):
            return path.name, path.read_bytes()

        with TemporaryDirectory() as runtime, patch('backend.shared_demo.load_catalog', return_value=entries):
            with TestClient(create_app(settings={}, runtime=Path(runtime))) as client:
                initial = client.post('/api/demo/analyses', files={'doc_s': file(source)})
                self.assertEqual(initial.status_code, 200, initial.text[:500])
                report = initial.json()
                url = '/api/demo/analyses/' + report['analysis_id']
                self.assertEqual(report['coverage']['targets_with_diff'], 0)
                self.assertEqual(report['coverage']['indirect_analysis'], 'NOT_RUN')
                self.assertIsNone(report['indirect_impacts'])
                self.assertEqual({item['reason'] for item in report['unresolved_amendments']},
                                 {'V1_SELECTION_REQUIRED'})
                self.assertEqual(len(report['effect_info']), 2)

                def submit(entry, base, amendment=source):
                    response = client.post(url + '/targets/' + quote(entry.number, safe=''),
                                           data={'candidate_id': entry.id},
                                           files={'doc_s': file(amendment), 'doc_v1': file(base)})
                    self.assertEqual(response.status_code, 200, response.text[:500])
                    return response.json()

                preview = client.get('/api/demo/targets/candidates/' + entries[0].id + '/preview')
                self.assertEqual(preview.status_code, 200, preview.text[:300])
                self.assertEqual(preview.json()['number'], entries[0].number)
                self.assertTrue(preview.json()['blocks'])
                self.assertTrue(preview.json()['preview_available'])
                with patch('backend.shared_demo.read_docx_blocks', side_effect=ValueError('unreadable preview')):
                    unavailable = client.get('/api/demo/targets/candidates/' + entries[0].id + '/preview')
                self.assertEqual(unavailable.status_code, 200)
                self.assertFalse(unavailable.json()['preview_available'])
                self.assertEqual(unavailable.json()['code'], 'V1_PREVIEW_UNAVAILABLE')
                self.assertEqual(client.get('/api/demo/targets/candidates/' + entries[0].id).content,
                                 paths[0].read_bytes())
                self.assertEqual(client.get('/api/demo/targets/candidates/unknown/preview').status_code, 404)

                first = submit(entries[0], paths[0])
                self.assertEqual(first['coverage']['targets_with_diff'], 1)
                self.assertEqual(first['targets'][0]['source_bindings']['v1']['content_sha256'],
                                 entries[0].digest)
                self.assertEqual(first['targets'][0]['source_bindings']['s'], report['amendment_document'])
                first_comparison = first['targets'][0]['report']['comparison_id']
                first_links = first['targets'][0]['instruction_results']
                self.assertTrue(any(len(ids) == 3 for ids in first_links.values()))

                result = next(item for item in first['targets'][0]['report']['results']
                              if item['amendment']['target_locator'] == 'Điều 14 / khoản 2')
                change, = result['semantic_diff']['changes']
                aspect, = change['aspects']
                score, = result['scoring']
                self.assertTrue(change['is_meaningful_change'])
                self.assertEqual(aspect['field_group'], 'PROCEDURE_AUTHORITY')
                self.assertIn('văn bản chứng nhận nội dung đăng ký', aspect['old_quote'])
                self.assertIn('01 bản sao Giấy chứng nhận', aspect['new_quote'])
                self.assertEqual({ref['document_id'] for ref in aspect['evidence']}, {'v1', 's'})
                self.assertEqual(score['change_id'], change['change_id'])
                self.assertIsNone(score['significance'])
                self.assertTrue(score['needs_review'])

                wrong = submit(entries[1], paths[0])
                self.assertEqual(wrong['errors'][0]['code'], 'V1_CANDIDATE_CHANGED')
                self.assertEqual(wrong['targets'][0]['report']['comparison_id'], first_comparison)
                swapped_s = submit(entries[0], paths[0], amendment=paths[1])
                self.assertEqual(swapped_s['errors'][0]['code'], 'ANALYSIS_SOURCE_MISMATCH')
                self.assertEqual(swapped_s['targets'][0]['report']['comparison_id'], first_comparison)

                final = submit(entries[1], paths[1])
                self.assertEqual(final['analysis_id'], report['analysis_id'])
                self.assertEqual(final['corpus_snapshot_id'], report['corpus_snapshot_id'])
                self.assertEqual(final['targets'][0]['report']['comparison_id'], first_comparison)
                self.assertIsNotNone(final['targets'][1]['report'])
                self.assertEqual(final['targets'][1]['source_bindings']['v1']['content_sha256'],
                                 entries[1].digest)
                direct = final['direct_conclusion']
                self.assertEqual(direct['statistics']['targets_with_diff'], 2)
                self.assertEqual(direct['statistics']['compared'], 79)
                self.assertEqual(direct['statistics']['operations'], {'AMEND': 36, 'ADD': 29, 'REPEAL': 14})
                self.assertEqual(len(final['unresolved_amendments']), 1)
                self.assertEqual(final['unresolved_amendments'][0]['reason'], 'QUOTED_TARGET_MISMATCH')
                self.assertEqual(direct['pending_targets'], [])
                self.assertEqual(first['direct_conclusion']['pending_targets'][0]['target_id'], entries[1].number)
                for claim in direct['conclusion']['statements']:
                    target = next(t for t in final['targets'] if t['target_id'] == claim['target_id'])
                    self.assertTrue(any(row['amendment']['amendment_id'] == claim['amendment_id']
                                        for row in target['report']['results']))
                self.assertEqual(final['status'], 'PARTIAL')
                self.assertEqual(client.get(url).json(), final)
                self.assertFalse(any(entry['target_id'] == entries[1].number for entry in final['errors']))
                self.assertEqual(client.get('/api/demo/analyses/unknown').status_code, 404)
            # Reopen the same SQLite database in a fresh application instance.
            with TestClient(create_app(settings={}, runtime=Path(runtime))) as restarted:
                self.assertEqual(restarted.get(url).json(), final)
                recent = restarted.get('/api/demo/analyses').json()['analyses']
                self.assertIn(final['analysis_id'], [entry['analysis_id'] for entry in recent])
                self.assertEqual(restarted.get(url + '/report.docx').status_code, 200)
                wrong = restarted.post(url + '/targets/' + quote(entries[1].number, safe=''),
                                       data={'candidate_id': entries[1].id},
                                       files={'doc_s': file(source), 'doc_v1': file(paths[0])}).json()
                self.assertEqual(wrong['targets'][0]['report'], final['targets'][0]['report'])
                self.assertEqual(wrong['targets'][1]['report'], final['targets'][1]['report'])
            import sqlite3
            from contextlib import closing
            with closing(sqlite3.connect(Path(runtime) / 'analysis.sqlite3')) as db:
                self.assertGreaterEqual(db.execute('SELECT count(*) FROM analysis_revisions').fetchone()[0], 2)
            from backend.app.s_analysis import PersistentAnalysisStore
            from fastapi import HTTPException
            left = PersistentAnalysisStore(Path(runtime) / 'analysis.sqlite3')
            right = PersistentAnalysisStore(Path(runtime) / 'analysis.sqlite3')
            aid = final['analysis_id']
            with self.assertRaises(HTTPException) as conflict:
                with left.access(aid) as old:
                    old.attempt_errors[entries[0].number] = {'code': 'OLD', 'message': 'Old update'}
                    with right.access(aid) as new:
                        new.attempt_errors[entries[0].number] = {'code': 'NEW', 'message': 'New update'}
            self.assertEqual(conflict.exception.detail['code'], 'ANALYSIS_CHANGED')
            with right.access(aid) as saved:
                self.assertEqual(saved.attempt_errors[entries[0].number]['code'], 'NEW')
            from copy import deepcopy
            from backend.app.schemas.s_report_validation import validate_s_report
            for corrupt in ('count', 'hash', 'mapping', 'unresolved'):
                invalid = deepcopy(final)
                if corrupt == 'count':
                    invalid['coverage']['targets_with_diff'] = 99
                elif corrupt == 'hash':
                    invalid['targets'][0]['source_bindings']['s']['content_sha256'] = '0' * 64
                elif corrupt == 'mapping':
                    invalid['targets'][0]['instruction_results'] = {'s:invalid': ['bogus']}
                else:
                    invalid['unresolved_amendments'][0]['amendment_id'] = 'missing'
                with self.subTest(corrupt=corrupt), self.assertRaises(ValueError):
                    validate_s_report(invalid)



    def test_pdf_preview_without_optional_reader_keeps_verified_candidate_available(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / 'data'
            data.mkdir()
            path = data / 'candidate.pdf'
            payload = b'%PDF-1.4\n% test candidate'
            path.write_bytes(payload)
            candidate = Candidate('99/2022/NĐ-CP', path, sha256(payload).hexdigest(), '', '',
                                  'test catalog', 'Test version')
            with patch('backend.shared_demo.load_catalog', return_value=[candidate]), patch.dict(
                    'sys.modules', {'fitz': None}), TestClient(create_app(settings={}, snapshot_root=root,
                                                                        runtime=root / 'runtime')) as client:
                endpoint = '/api/demo/targets/candidates/' + candidate.id
                preview = client.get(endpoint + '/preview')
                self.assertEqual(preview.status_code, 200)
                self.assertFalse(preview.json()['preview_available'])
                self.assertEqual(client.get(endpoint).content, payload)
                path.write_bytes(payload + b'changed')
                self.assertEqual(client.get(endpoint + '/preview').status_code, 404)

    def test_same_number_targets_use_cited_authority_and_date_before_comparison(self):
        folder = ROOT / 'data/legal-dataset-study/data/lightrag'
        number = '55/2006/QĐ-UBND'
        entries = []
        for key, issuer, date in [(49067, 'UBND tỉnh Quảng Nam', '15/12/2006'),
                                   (56281, 'UBND tỉnh Quảng Ngãi', '22/09/2006')]:
            path = folder / f'55_2006_QĐ-UBND-{key}.docx'
            entries.append(Candidate(number, path, sha256(path.read_bytes()).hexdigest(),
                                     '', date, 'test catalog', 'History unverified', issuing_body=issuer))
        correct, wrong = entries
        with TemporaryDirectory() as runtime, patch('backend.shared_demo.load_catalog', return_value=entries):
            with TestClient(create_app(settings={}, runtime=Path(runtime))) as client:
                for citation in [
                    ' của Ủy ban nhân dân tỉnh Quảng Nam',
                    ' ngày 15 tháng 12 năm 2006',
                    ' ngày 15 tháng 12 năm 2006 của UBND tỉnh Quảng Nam',
                ]:
                    with self.subTest(citation=citation):
                        s = docx(f'Điều 1. Sửa đổi một số điều của Quyết định số {number}{citation}',
                                 'Điều 1 được sửa đổi như sau:', '“Điều 1. Nội dung mới kiểm thử.”')
                        files = {'doc_s': ('s.docx', s)}
                        initial = client.post('/api/demo/analyses', files=files).json()
                        target, = initial['targets']
                        self.assertEqual([entry['id'] for entry in target['candidates']], [correct.id])
                        endpoint = f"/api/demo/analyses/{initial['analysis_id']}/targets/{quote(number, safe='')}"
                        wrong_files = {**files, 'doc_v1': (wrong.path.name, wrong.path.read_bytes())}
                        rejected = client.post(endpoint, files=wrong_files).json()
                        self.assertEqual(rejected['errors'][0]['code'], 'V1_IDENTITY_MISMATCH')
                        self.assertEqual(rejected['coverage']['targets_with_diff'], 0)
                        self.assertIsNone(rejected['targets'][0]['report'])

                        legacy = client.post('/api/compare', files=wrong_files)
                        self.assertEqual(legacy.status_code, 422)
                        self.assertEqual(legacy.json()['detail']['code'], 'V1_IDENTITY_MISMATCH')

                        accepted = client.post(endpoint, data={'candidate_id': correct.id},
                            files={**files, 'doc_v1': (correct.path.name, correct.path.read_bytes())}).json()
                        self.assertEqual(accepted['errors'], [])
                        self.assertEqual(accepted['coverage']['targets_with_diff'], 1)
                        self.assertEqual(accepted['targets'][0]['source_bindings']['v1']['content_sha256'],
                                         correct.digest)

                s = docx(f'Điều 1. Sửa đổi một số điều của Quyết định số {number}',
                         'Điều 1 được sửa đổi như sau:', '“Điều 1. Nội dung mới kiểm thử.”')
                files = {'doc_s': ('s.docx', s)}
                initial = client.post('/api/demo/analyses', files=files).json()
                endpoint = f"/api/demo/analyses/{initial['analysis_id']}/targets/{quote(number, safe='')}"
                ambiguous = client.post(endpoint, data={'candidate_id': correct.id},
                    files={**files, 'doc_v1': (correct.path.name, correct.path.read_bytes())}).json()
                self.assertEqual(ambiguous['errors'][0]['code'], 'V1_IDENTITY_AMBIGUOUS')
                self.assertEqual(ambiguous['coverage']['targets_with_diff'], 0)


if __name__ == '__main__':
    unittest.main()

class SAnalysisContextTests(unittest.TestCase):
    def test_selected_target_uses_shared_retrieval_service(self):
        from backend.app.context.shared_service import SharedContextService
        from test.context_suite.test_shared_demo import DoubleOwnedServer, SETTINGS
        from test.demo_suite.test_web_demo import base_docx, amendment_docx
        base = docx("Số: 01/2020/NĐ-CP", "Điều 2. Thời hạn", "Phải báo cáo trong 30 ngày.")
        amendment = amendment_docx("Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của văn bản số 01/2020/NĐ-CP.")
        for enabled in (False, True):
            with self.subTest(enabled=enabled), TemporaryDirectory() as directory:
                service = SharedContextService(ROOT, directory, SETTINGS if enabled else {},
                    **({"server_factory": DoubleOwnedServer} if enabled else {}))
                with patch("backend.shared_demo.load_catalog", return_value=[]), TestClient(create_app(service=service)) as client:
                    report = client.post("/api/demo/analyses", files={"doc_s":("s.docx",amendment)}).json()
                    target = report["targets"][0]["target_id"]
                    response = client.post("/api/demo/analyses/"+report["analysis_id"]+"/targets/"+quote(target,safe=""),
                        files={"doc_s":("s.docx",amendment),"doc_v1":("v1.docx",base)})
                    self.assertEqual(response.status_code,200,response.text)
                    result=response.json()
                    selected=result["targets"][0]
                    self.assertIsNotNone(selected["report"])
                    if enabled:
                        self.assertTrue(selected["retrieval"]["items"])
                        self.assertNotEqual(result["coverage"]["retrieval"],"NOT_RUN")
                        self.assertTrue(any(item["evidence"] for item in selected["retrieval"]["items"]))
                    else:
                        self.assertEqual(result["coverage"]["retrieval"],"NOT_RUN")
                    self.assertTrue(any(item["text_diff"] for item in selected["report"]["results"]))
