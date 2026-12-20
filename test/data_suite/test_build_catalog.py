import csv
import hashlib
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "data" / "legal-dataset-study"
if str(STUDY) not in sys.path:
    sys.path.insert(0, str(STUDY))

import build_catalog


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


class BuildCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data/legal-dataset-study/data"
        self.corpus_dir = self.data_dir / "lightrag"
        self.corpus_dir.mkdir(parents=True, exist_ok=True)

        self.f1 = self.corpus_dir / "10_2020_TT-BTP-00123.docx"
        self.f2 = self.corpus_dir / "11_2020_TT-BTP-999.docx"
        self.f1.write_bytes(b"PK-fake-docx-1")
        self.f2.write_bytes(b"PK-fake-docx-2")

        cand_fields = [
            "id", "title", "so_ky_hieu", "ngay_ban_hanh", "loai_van_ban",
            "download_status", "download_result", "download_path",
            "resolved_document_number", "document_number_evidence",
            "docx_sha256", "source_html_sha256",
        ]
        _write_csv(self.data_dir / "ung_vien_dan_su.csv", cand_fields, [
            {
                "id": "00123", "title": "Van ban co so 0 dau", "so_ky_hieu": "10/2020/TT-BTP",
                "download_status": "success", "download_result": "converted: OK",
                "download_path": "data/legal-dataset-study/data/lightrag/10_2020_TT-BTP-00123.docx",
                "docx_sha256": hashlib.sha256(b"PK-fake-docx-1").hexdigest(),
                "source_html_sha256": "a" * 64,
            },
            {
                "id": "222", "title": "HTML rong", "so_ky_hieu": "12/2020/TT-BTP",
                "download_status": "failed", "download_result": "empty_or_invalid_html: rong",
                "source_html_sha256": "b" * 64,
            },
            {
                "id": "hhtquyetdinh_657", "title": "Khong thay", "so_ky_hieu": "13/2020/QĐ-UBND",
                "download_status": "failed", "download_result": "not_found: missing",
            },
            {
                "id": "999", "title": "Unverified", "so_ky_hieu": "11/2020/TT-BTP",
                "download_status": "failed", "download_result": "skipped_unverified: existing",
                "download_path": "data/legal-dataset-study/data/lightrag/11_2020_TT-BTP-999.docx",
            },
        ])
        _write_csv(self.data_dir / "docx_failures.csv",
                   ["id", "so_ky_hieu", "title", "failure_stage", "failure_code", "failure_detail", "dataset_revision", "last_attempt_at", "source_html_sha256"],
                   [
                       {"id": "222", "so_ky_hieu": "12/2020/TT-BTP", "failure_stage": "html_validation", "failure_code": "empty_or_invalid_html", "failure_detail": "rong", "source_html_sha256": "b" * 64},
                       {"id": "hhtquyetdinh_657", "so_ky_hieu": "13/2020/QĐ-UBND", "failure_stage": "source_lookup", "failure_code": "not_found", "failure_detail": "missing"},
                       {"id": "999", "so_ky_hieu": "11/2020/TT-BTP", "failure_stage": "existing_file_check", "failure_code": "skipped_unverified", "failure_detail": "existing"},
                   ])
        _write_csv(self.data_dir / "corpus_quality_audit.csv",
                   ["id", "quality_status", "flags", "source_sha256", "docx_sha256", "dataset_revision"],
                   [{"id": "00123", "quality_status": "PASS_SAMPLED", "flags": "", "source_sha256": "a" * 64, "docx_sha256": hashlib.sha256(b"PK-fake-docx-1").hexdigest(), "dataset_revision": "8977887"}])
        _write_csv(self.data_dir / "document_number_audit.csv",
                   ["id", "check_status", "html_sha256", "checked_at"],
                   [{"id": "00123", "check_status": "MATCH", "html_sha256": "a" * 64, "checked_at": "2026-12-01T00:00:00+00:00"}])
        _write_csv(self.root / "data/manifest.csv",
                   ["pair_id", "lineage_id", "document_id", "role", "format", "local_path", "sha256", "review_status"],
                   [{"pair_id": "case_09", "lineage_id": "L", "document_id": "th1nhng0:00123", "role": "BASE", "format": "DOCX", "local_path": "data/raw/case_09/a.docx", "sha256": "c" * 64, "review_status": "UNREVIEWED"}])

    def tearDown(self):
        self.tmp.cleanup()

    def test_build_catalog_preserves_text_ids_and_never_mutates_csv(self):
        csv_paths = list(self.root.rglob("*.csv"))
        before = {p: p.read_bytes() for p in csv_paths}
        out_db = self.root / "runtime/catalog/catalog.sqlite"

        summary = build_catalog.build_catalog(root=self.root, output_path=out_db)
        self.assertEqual(summary["documents"], 4)
        self.assertEqual(summary["files"], 2)
        self.assertEqual(summary["cases"], 1)
        self.assertEqual(summary["source_error_ids"]["total"], 2)

        summary2 = build_catalog.build_catalog(root=self.root, output_path=out_db)
        self.assertEqual(summary2["audits"], summary["audits"])

        for p, raw in before.items():
            self.assertEqual(p.read_bytes(), raw, f"CSV bi thay doi: {p}")

        conn = sqlite3.connect(str(out_db))
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({"documents", "files", "audits", "cases"} <= tables)

            row = conn.execute("SELECT id, typeof(id), source_html_sha256 FROM documents WHERE id = '00123'").fetchone()
            self.assertEqual(row, ("00123", "text", "a" * 64))

            link_map = dict(conn.execute("SELECT document_id, link_status FROM files").fetchall())
            self.assertEqual(link_map["00123"], "mapped_success")
            self.assertEqual(link_map["999"], "mapped_unverified")

            err_ids = [r[0] for r in conn.execute(
                "SELECT id FROM documents WHERE failure_code IN ('empty_or_invalid_html', 'not_found') ORDER BY id"
            )]
            self.assertEqual(err_ids, ["222", "hhtquyetdinh_657"])

            case_row = conn.execute("SELECT document_id, dataset_id FROM cases").fetchone()
            self.assertEqual(case_row, ("th1nhng0:00123", "00123"))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
