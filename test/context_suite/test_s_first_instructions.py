"""Target lookup and linking read S the same way in the S-first flow."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import quote

from fastapi.testclient import TestClient

from backend.app.document_processing.target_lookup import Candidate
from backend.shared_demo import create_app
from test.demo_suite.test_web_demo import docx

NUMBER = '32/2014/TT-BCT'
TITLE = f'Thông tư sửa đổi, bổ sung một số điều của Thông tư số {NUMBER}'
BASE = docx(f'Số: {NUMBER}', 'Điều 3. Hạn', '1. Cũ ba.', 'Điều 5. Phí', '1. Cũ năm.')


class SFirstInstructionTests(unittest.TestCase):
    def run_s(self, *paragraphs, base=BASE):
        """Discover targets from S alone, then compare the V1 the catalog offers."""
        source = ('s.docx', docx(*paragraphs))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'v1.docx'
            path.write_bytes(base)
            entry = Candidate(NUMBER, path, sha256(base).hexdigest(), '', '', 'test catalog', 'Test version')
            with patch('backend.shared_demo.load_catalog', return_value=[entry]), \
                    TestClient(create_app(settings={}, runtime=Path(tmp) / 'runtime')) as client:
                found = client.post('/api/demo/analyses', files={'doc_s': source})
                self.assertEqual(found.status_code, 200, found.text[:500])
                found = found.json()
                if not found['targets']:
                    return found, None
                url = '/api/demo/analyses/' + found['analysis_id']
                compared = client.post(f'{url}/targets/{quote(NUMBER, safe="")}', data={'candidate_id': entry.id},
                                       files={'doc_s': source, 'doc_v1': ('v1.docx', base)})
                self.assertEqual(compared.status_code, 200, compared.text[:500])
                self.assertEqual(client.get(url).json(), compared.json())
                self.assertEqual(client.get(url + '/report.docx').status_code, 200)
                return found, compared.json()

    def results(self, report):
        target, = report['targets']
        rows = {row['amendment']['amendment_id']: row['amendment'] for row in target['report']['results']}
        return {key: [rows[aid] for aid in ids] for key, ids in target['instruction_results'].items()}

    def test_target_named_only_in_the_title_is_found_and_compared(self):
        found, compared = self.run_s(TITLE, 'Căn cứ Luật Điện lực;',
                                     'Điều 1. Sửa đổi, bổ sung Điều 5 như sau:', '“Điều 5. Phí mới.”')
        target, = found['targets']
        self.assertEqual(target['target_id'], NUMBER)
        self.assertEqual([item['reason'] for item in found['unresolved_amendments']], ['V1_SELECTION_REQUIRED'])
        self.assertEqual(target['instructions'][0]['scope_quote'], TITLE)
        self.assertEqual(compared['unresolved_amendments'], [])
        (item,), = self.results(compared).values()
        self.assertEqual((item['target_locator'], item['after_text']), ('Điều 5', 'Điều 5. Phí mới.'))

    def test_title_naming_two_documents_leaves_the_target_open(self):
        found, _ = self.run_s('Sửa đổi Thông tư số 32/2014/TT-BCT và Thông tư số 99/2013/TT-BCT',
                              'Căn cứ Luật Điện lực;', 'Điều 1. Sửa đổi, bổ sung Điều 5 như sau:', '“Điều 5. Mới.”')
        self.assertTrue(any(item['instruction']['quote'].startswith('Điều 1.') and item['target_id'] is None
                            for item in found['unresolved_amendments']))

    HEAD = 'Điều 1. Sửa đổi, bổ sung một số điều như sau:'
    MERGED = ('1. Sửa đổi, bổ sung khoản 1 Điều 3 như sau:\n“1. Mới ba.”\n'
              '2. Sửa đổi, bổ sung khoản 1 Điều 5 như sau:\n“1. Mới năm.”')

    def test_two_commands_in_one_block_stay_two_instructions(self):
        found, compared = self.run_s(TITLE, 'Căn cứ Luật Điện lực;', self.HEAD, self.MERGED)
        pending = found['unresolved_amendments']
        self.assertEqual(len(pending), 2)
        self.assertEqual(len({item['instruction_id'] for item in pending}), 2)
        self.assertEqual({tuple(item['instruction']['source_refs']) for item in pending}, {('block:4',)})
        self.assertEqual(found['direct_conclusion']['statistics']['unresolved_instructions'], 2)

        results = self.results(compared)
        self.assertEqual(set(results), {item['instruction_id'] for item in pending})
        self.assertEqual([[item['after_text'] for item in items] for items in results.values()],
                         [['1. Mới ba.'], ['1. Mới năm.']])
        self.assertEqual(compared['direct_conclusion']['statistics']['compared'], 2)
        self.assertEqual(compared['unresolved_amendments'], [])

    def test_one_held_command_does_not_hide_behind_its_neighbour(self):
        found, compared = self.run_s(TITLE, 'Căn cứ Luật Điện lực;', self.HEAD, self.MERGED.replace('Điều 5', 'Điều 9'))
        held, = compared['unresolved_amendments']
        self.assertEqual(held['instruction_id'], found['unresolved_amendments'][1]['instruction_id'])
        self.assertTrue(held['instruction']['quote'].startswith('2. '))

    def test_a_block_with_one_command_keeps_its_id(self):
        found, _ = self.run_s(TITLE, 'Căn cứ Luật Điện lực;', self.HEAD, 'Sửa đổi khoản 1 Điều 3 như sau: “1. Mới.”')
        self.assertEqual([item['instruction_id'] for item in found['unresolved_amendments']], ['s:block:4'])


if __name__ == '__main__':
    unittest.main()
