import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "data" / "legal-dataset-study"
if str(STUDY) not in sys.path:
    sys.path.insert(0, str(STUDY))

import open_document
import source_cache


VALID_HTML = (
    "<html><body>"
    "<p>BỘ TƯ PHÁP - Thông tư số 10/2020/TT-BTP</p>"
    "<p>Điều 1. Phạm vi điều chỉnh. Thông tư này quy định chi tiết thi hành một số điều của "
    "Bộ luật Dân sự về giao dịch dân sự, hợp đồng dân sự, quyền sở hữu và nghĩa vụ bồi thường "
    "thiệt hại ngoài hợp đồng áp dụng thống nhất trên phạm vi cả nước.</p>"
    "<p>Điều 2. Đối tượng áp dụng. Áp dụng đối với cơ quan, tổ chức, cá nhân có liên quan trong "
    "việc xác lập, thực hiện và chấm dứt hợp đồng dân sự theo đúng quy định của pháp luật hiện hành.</p>"
    "<p>Điều 3. Hiệu lực thi hành. Thông tư này có hiệu lực kể từ ngày 01 tháng 01 năm 2021.</p>"
    "</body></html>"
)
EMPTY_HTML = "<html><body>   </body></html>"


def _write_sample_cache(cache_dir: Path, rows: list[dict], *, revision: str = source_cache.REVISION) -> str:
    cache_dir.mkdir(parents=True, exist_ok=True)
    table = pa.table({
        "id": pa.array([r["id"] for r in rows], type=pa.string()),
        "content_html": pa.array([r["content_html"] for r in rows], type=pa.string()),
    })
    parquet_path = cache_dir / source_cache.PARQUET_FILENAME
    pq.write_table(table, parquet_path)
    sha = source_cache.sha256_file(parquet_path)
    meta = {
        "dataset": source_cache.DATASET,
        "revision": revision,
        "source_url": source_cache.source_url(revision),
        "downloaded_at": "2026-12-20T00:00:00+00:00",
        "size_bytes": parquet_path.stat().st_size,
        "num_rows": len(rows),
        "sha256": sha,
    }
    (cache_dir / source_cache.META_FILENAME).write_text(
        json.dumps(meta, ensure_ascii=False), encoding="utf-8"
    )
    return sha


class _FakeResponse(io.BytesIO):
    def __init__(self, payload: bytes, headers: dict[str, str] | None = None):
        super().__init__(payload)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class SourceCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.cache_dir = self.base / "cache"
        self.rows = [
            {"id": "00123", "content_html": VALID_HTML},
            {"id": "15289", "content_html": VALID_HTML},
            {"id": "empty-1", "content_html": EMPTY_HTML},
            {"id": "hhtquyetdinh_657", "content_html": VALID_HTML},
        ]
        self.sha = _write_sample_cache(self.cache_dir, self.rows)

    def tearDown(self):
        self.tmp.cleanup()

    def test_get_content_preserves_leading_zero_and_hashes_html(self):
        rec = source_cache.get_content("00123", cache_dir=self.cache_dir)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["id"], "00123")
        self.assertEqual(rec["content_html"], VALID_HTML)
        self.assertEqual(rec["source_html_sha256"], hashlib.sha256(VALID_HTML.encode("utf-8")).hexdigest())
        self.assertEqual(len(rec["source_html_sha256"]), 64)
        self.assertIsNone(source_cache.get_content("does-not-exist", cache_dir=self.cache_dir))

    def test_verify_rejects_corrupt_parquet(self):
        (self.cache_dir / source_cache.PARQUET_FILENAME).write_bytes(b"not-a-parquet")
        with self.assertRaises(source_cache.CacheIntegrityError):
            source_cache.verify_cache(self.cache_dir)

    def test_verify_rejects_wrong_hash_and_missing_meta(self):
        bad_sha = "0" * 64
        with self.assertRaises(source_cache.CacheIntegrityError):
            source_cache.verify_cache(self.cache_dir, expected_sha256=bad_sha)
        (self.cache_dir / source_cache.META_FILENAME).unlink()
        with self.assertRaises(source_cache.CacheIntegrityError):
            source_cache.verify_cache(self.cache_dir)

    def test_verify_rejects_wrong_revision(self):
        other_dir = self.base / "other_cache"
        _write_sample_cache(other_dir, self.rows, revision="deadbeefdeadbeef")
        with self.assertRaises(source_cache.CacheIntegrityError):
            source_cache.verify_cache(other_dir, revision=source_cache.REVISION)

    def test_download_cache_rejects_hash_mismatch_and_cleans_tmp(self):
        raw = (self.cache_dir / source_cache.PARQUET_FILENAME).read_bytes()
        dl_dir = self.base / "dl"
        with self.assertRaises(source_cache.CacheIntegrityError):
            source_cache.download_cache(
                dl_dir,
                expected_sha256="f" * 64,
                opener=lambda req, timeout=120: _FakeResponse(raw, {"Content-Length": str(len(raw))}),
            )
        self.assertFalse((dl_dir / source_cache.PARQUET_FILENAME).exists())
        self.assertEqual(list(dl_dir.glob("*.tmp")), [])

    def test_open_document_cache_and_stream_record_html_hash(self):
        expected_valid = hashlib.sha256(VALID_HTML.encode("utf-8")).hexdigest()
        expected_empty = hashlib.sha256(EMPTY_HTML.encode("utf-8")).hexdigest()
        for mode in ("cache", "stream"):
            case_dir = self.base / f"run_{mode}"
            out_dir = case_dir / "out"
            cand = case_dir / "ung_vien.csv"
            case_dir.mkdir(parents=True, exist_ok=True)
            with cand.open("w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["id", "so_ky_hieu", "title"])
                w.writeheader()
                w.writerow({"id": "00123", "so_ky_hieu": "10/2020/TT-BTP", "title": "Thông tư thử nghiệm"})
                w.writerow({"id": "empty-1", "so_ky_hieu": "11/2020/TT-BTP", "title": "HTML rỗng"})

            kwargs = dict(
                candidates_path=cand,
                output_dir=out_dir,
                manifest_path=case_dir / "no_manifest.csv",
                manifest_root=self.base,
                convert_docx=True,
                source=mode,
            )
            if mode == "cache":
                kwargs["cache_dir"] = self.cache_dir
                kwargs["expected_parquet_sha256"] = self.sha
            else:
                kwargs["stream_factory"] = lambda: [
                    {"id": "00123", "content_html": VALID_HTML},
                    {"id": "empty-1", "content_html": EMPTY_HTML},
                ]

            report = open_document.download_documents(["00123", "empty-1"], **kwargs)
            self.assertEqual(report["source"], mode)
            self.assertEqual(report["counts"]["converted"], 1)
            rejected = report["counts"].get("source_quality_rejected", 0) + report["counts"].get("empty_or_invalid_html", 0)
            self.assertEqual(rejected, 1)

            with cand.open(encoding="utf-8-sig", newline="") as f:
                rows = {r["id"]: r for r in csv.DictReader(f)}
            self.assertEqual(rows["00123"]["source_html_sha256"], expected_valid)
            self.assertEqual(rows["empty-1"]["source_html_sha256"], expected_empty)

            fail_csv = case_dir / "docx_failures.csv"
            with fail_csv.open(encoding="utf-8-sig", newline="") as f:
                fails = {r["id"]: r for r in csv.DictReader(f)}
            self.assertIn(fails["empty-1"]["failure_code"], {"source_quality_rejected", "empty_or_invalid_html"})
            self.assertEqual(fails["empty-1"]["source_html_sha256"], expected_empty)


if __name__ == "__main__":
    unittest.main()
