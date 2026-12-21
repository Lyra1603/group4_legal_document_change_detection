import csv
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('rename_id_files', ROOT/'data/legal-dataset-study/archive/rename_docx_with_ids.py')
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)

class FilenameMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.folder=self.root/migration.STUDY
        self.corpus=self.folder/'lightrag'
        self.corpus.mkdir(parents=True)
        self.old=self.corpus/'33_2024_QĐ-UBND.docx'
        with zipfile.ZipFile(self.old,'w') as archive:
            archive.writestr('word/document.xml','<document>Original content</document>')
        self.original=self.old.read_bytes()
        relative=self.old.relative_to(self.root).as_posix()
        self.rows=[dict(id='1',so_ky_hieu='33/2024/QĐ-UBND',title='A',download_status='success',download_path=relative),
                   dict(id='2',so_ky_hieu='33/2024/QĐ-UBND',title='B',download_status='failed',download_path=relative)]
        self.catalog=self.folder/'ung_vien_dan_su.csv'
        self.write(self.catalog,list(self.rows[0]),self.rows)
        self.metadata=self.folder/'metadata.csv'
        self.write(self.metadata,['id','so_ky_hieu','title'],[{k:r[k] for k in ('id','so_ky_hieu','title')} for r in self.rows])

    def write(self,path,columns,rows):
        with path.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=columns);writer.writeheader();writer.writerows(rows)

    def test_collision_paths_preserve_ids_status_and_bytes(self):
        metadata=self.metadata.read_bytes()
        result=migration.migrate(self.root,True)
        self.assertEqual(result['renamed'],1)
        self.assertFalse(self.old.exists())
        target=self.corpus/'33_2024_QĐ-UBND-1.docx'
        self.assertEqual(target.read_bytes(),self.original)
        rows=migration.read_csv(self.catalog)[1]
        self.assertEqual([r['id'] for r in rows],['1','2'])
        self.assertEqual([r['download_status'] for r in rows],['success','failed'])
        self.assertEqual(Path(rows[0]['download_path']).name,'33_2024_QĐ-UBND-1.docx')
        self.assertEqual(Path(rows[1]['download_path']).name,'33_2024_QĐ-UBND-2.docx')
        self.assertFalse((self.root/rows[1]['download_path']).exists())
        self.assertEqual(self.metadata.read_bytes(),metadata)
        self.assertEqual(migration.migrate(self.root,True)['renamed'],0)

    def test_preview_does_not_change_files(self):
        before=self.catalog.read_bytes()
        self.assertEqual(migration.migrate(self.root)['renamed'],1)
        self.assertTrue(self.old.exists())
        self.assertEqual(self.catalog.read_bytes(),before)
        self.assertFalse((self.folder/'docx_filename_migration.csv').exists())

    def test_ambiguous_identity_refuses_before_moving_anything(self):
        self.rows[1]['download_status']='success'
        self.write(self.catalog,list(self.rows[0]),self.rows)
        before=self.catalog.read_bytes()
        with self.assertRaises(ValueError):migration.migrate(self.root,True)
        self.assertTrue(self.old.exists())
        self.assertEqual(self.catalog.read_bytes(),before)

    def test_existing_target_is_never_overwritten(self):
        target=self.corpus/'33_2024_QĐ-UBND-1.docx'
        target.write_bytes(b'preserve')
        with self.assertRaises((FileExistsError, ValueError)):migration.migrate(self.root,True)
        self.assertEqual(target.read_bytes(),b'preserve')
        self.assertEqual(self.old.read_bytes(),self.original)


    def test_long_windows_path_keeps_full_name_and_content(self):
        source=self.root/('x'*180+'.docx')
        source.write_bytes(self.original)
        target=source.with_name(source.stem+'-'+'a'*50+'.docx')
        migration.native_path(source).rename(migration.native_path(target))
        self.assertEqual(migration.native_path(target).read_bytes(),self.original)
        self.assertFalse(source.exists())
        migration.native_path(target).unlink()


    def test_long_number_shortens_only_display_part(self):
        identity='041bc220-5b2d-11f1-b5ce-791da9a91ea9'
        number='09/2025/TTLT-VKSNDTC-TANDTC-KTNN-TTCP-BCA-BTP-BTC-BCT-BXD-BYT-BNNMT-BVHTTDL-BDTTG'
        name=migration.dataset_docx_filename(number,identity)
        self.assertLessEqual(len(name),100)
        self.assertTrue(name.endswith('-'+identity+'.docx'))
        self.assertIn('~',name)
