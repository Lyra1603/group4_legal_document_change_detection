"""Offline B1 checks, including the actual downloader's queue reader."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / 'data/legal-dataset-study'
sys.path.insert(0, str(SCRIPTS))
try:
    import download_relationships as rel
    import build_relation_queue as queue
finally:
    sys.path.pop(0)


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=SCRIPTS.parents[1])
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.graph = dict(nodes=[dict(id='a', dataset_id='001'), dict(id='b', dataset_id='02')],
                          edges=[dict(source_id='a', target_id='b', relation='AMENDS')])

    def test_direction_duplicates_missing_and_comparison(self):
        records = [('02','001','Văn bản sửa đổi')] * 2 + [
            ('02','001','Văn bản bổ sung'), ('001','02','Căn cứ'),
            ('001','404','Hợp nhất'), ('02','001','Văn bản HD, QĐ chi tiết')]
        numbers = {'001':'S', '02':'V1'}
        report = rel.normalize(records, numbers, set(numbers), self.graph, self.folder)
        edges = list(rel.rows(self.folder/'relationships.csv'))
        self.assertEqual([e['relation'] for e in edges], ['AMENDS','SUPPLEMENTS','OTHER','GUIDES'])
        self.assertTrue(all(e['source_id']=='001' and e['target_number']=='V1' for e in edges))
        self.assertEqual(edges[0]['raw_label'], 'Văn bản sửa đổi')
        self.assertEqual(report['duplicates'], 1)
        self.assertEqual(report['comparison']['overlap_ratio'], .5)
        self.assertEqual(report['other_labels'], {'Căn cứ':1})
        self.assertEqual(next(rel.rows(self.folder/'missing_relationships.csv'))['missing_side'], 'target')

    def test_priority_and_unique_ids(self):
        edges = [dict(source_id=a, target_id=b, relation=k) for a,b,k in [
            ('C','A','CONSOLIDATES'), ('D','A','CONSOLIDATES'), ('C','B','SUPPLEMENTS'),
            ('A','B','AMENDS'), ('E','B','REPLACES'), ('F','G','AMENDS'), ('B','A','AMENDS')]]
        result = queue.priorities(edges, {'A','B'}, {'B'})
        self.assertEqual({i:v[0] for i,v in result.items()}, {'A':1,'C':2,'D':3})

    def test_dry_run_is_offline(self):
        subprocess.run([sys.executable, SCRIPTS/'download_relationships.py', '--dry-run',
                        '--output', self.folder], check=True, capture_output=True)
        self.assertFalse(list(self.folder.iterdir()))

    def test_real_downloader_dry_run(self):
        fields = ['id','so_ky_hieu','title'] + [f'f{i}' for i in range(14)]
        for file, ids in [('metadata.csv',['001','02','03']),('ung_vien_dan_su.csv',['02','001'])]:
            with (self.folder/file).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for i in ids:
                    writer.writerow(dict(id=i,so_ky_hieu=i+'/2020/TT-BTP',title='Document '+i))
        corpus = self.folder/'lightrag'
        corpus.mkdir()
        (corpus/'02_2020_TT-BTP.docx').touch()
        rel.normalize([('001','02','Sửa đổi, bổ sung'),('03','02','Hợp nhất')],
                      {'001':'S','02':'V1','03':'VBHN'}, {'001','02'}, self.graph, self.folder)
        self.assertEqual(queue.build(self.folder, self.folder, self.folder), {1:1,3:1})
        path = self.folder/'relation_queue.csv'
        before = path.read_bytes()
        self.assertEqual(len(next(rel.rows(path))), 19)
        report = self.folder/'report.json'
        subprocess.run([sys.executable, SCRIPTS/'open_document.py','--candidates',path,
                               '--report',report,
                               '--all-candidates','--dry-run','--output-dir',self.folder/'trial'],
                              check=True, capture_output=True)
        results = json.loads(report.read_text(encoding='utf-8'))['results']
        self.assertEqual([r['id'] for r in results], ['001','03'])
        self.assertEqual(before, path.read_bytes())
