from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from docx import Document

ROOT = Path(__file__).resolve().parents[2]
STUDY = ROOT / "data" / "legal-dataset-study"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(STUDY) not in sys.path:
    sys.path.insert(0, str(STUDY))

import build_catalog
import fetch_official_source

try:
    import pymupdf
except ImportError:
    pymupdf = None

try:
    import pdf2docx  # noqa: F401
except ImportError:
    pdf2docx = None


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _build_minimal_text_pdf_bytes() -> bytes:
    """Minimal valid PDF 1.4 with an extractable ASCII text stream for offline tests."""
    content = (
        b"BT /F1 12 Tf 50 750 Td (BO TU PHAP - So: 12/2020/TT-BTP) Tj "
        b"0 -24 Td (Dieu 1. Pham vi dieu chinh va doi tuong ap dung trong linh vuc dan su.) Tj "
        b"0 -20 Td (Dieu 2. Hieu luc thi hanh ke tu ngay ky ban hanh van ban nay.) Tj ET"
    )
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"5 0 obj << /Length " + str(len(content)).encode("ascii") + b" >>\nstream\n" + content + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


class FetchOfficialSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data" / "legal-dataset-study" / "data"
        self.corpus_dir = self.data_dir / "lightrag"
        self.corpus_dir.mkdir(parents=True, exist_ok=True)
        self.local_fixtures = self.root / "fixtures"
        self.local_fixtures.mkdir(parents=True, exist_ok=True)

        existing_docx = self.corpus_dir / "10_2020_TT-BTP-00100.docx"
        doc = Document()
        doc.add_paragraph("Thông tư số 10/2020/TT-BTP")
        doc.add_paragraph("Điều 1. Nội dung đã có trong kho.")
        doc.save(existing_docx)
        existing_sha = hashlib.sha256(existing_docx.read_bytes()).hexdigest()

        cand_fields = [
            "id", "title", "so_ky_hieu", "ngay_ban_hanh", "loai_van_ban",
            "ngay_dang_cong_bao", "co_quan_ban_hanh",
            "download_status", "download_result", "download_path",
            "resolved_document_number", "document_number_evidence",
            "docx_sha256", "source_html_sha256",
        ]
        _write_csv(self.data_dir / "ung_vien_dan_su.csv", cand_fields, [
            {
                "id": "00100",
                "title": "Thông tư đã tải thành công",
                "so_ky_hieu": "10/2020/TT-BTP",
                "ngay_ban_hanh": "01/05/2020",
                "loai_van_ban": "Thông tư",
                "ngay_dang_cong_bao": "15/05/2020",
                "co_quan_ban_hanh": "Bộ Tư pháp",
                "download_status": "success",
                "download_result": "converted: OK",
                "download_path": "data/legal-dataset-study/data/lightrag/10_2020_TT-BTP-00100.docx",
                "resolved_document_number": "10/2020/TT-BTP",
                "docx_sha256": existing_sha,
                "source_html_sha256": "a" * 64,
            },
            {
                "id": "00201",
                "title": "Thông tư số 12/2020/TT-BTP hướng dẫn thi hành án dân sự",
                "so_ky_hieu": "12/2020/TT-BTP",
                "ngay_ban_hanh": "10/06/2020",
                "loai_van_ban": "Thông tư",
                "ngay_dang_cong_bao": "25/06/2020",
                "co_quan_ban_hanh": "Bộ Tư pháp",
                "download_status": "failed",
                "download_result": "empty_or_invalid_html: HTML không có chữ trong body",
                "source_html_sha256": "b" * 64,
            },
            {
                "id": "145918",
                "title": "Thông tư số 08/2020/TT-BTP sửa đổi tiêu chuẩn ngạch thi hành án dân sự",
                "so_ky_hieu": "08/2020/TT-BTP",
                "ngay_ban_hanh": "28/12/2020",
                "loai_van_ban": "Thông tư",
                "ngay_dang_cong_bao": "15/01/2021",
                "co_quan_ban_hanh": "Bộ Tư pháp",
                "download_status": "failed",
                "download_result": "empty_or_invalid_html: HTML không có chữ trong body",
                "source_html_sha256": "c" * 64,
            },
            {
                "id": "183621",
                "title": "Quyết định số 62/2025/QĐ-UBND định mức đăng ký đất đai",
                "so_ky_hieu": "62/2025/QĐ-UBND",
                "ngay_ban_hanh": "10/09/2025",
                "loai_van_ban": "Quyết định",
                "ngay_dang_cong_bao": "",
                "co_quan_ban_hanh": "UBND Tỉnh Nghệ An",
                "download_status": "failed",
                "download_result": "not_found: Không tìm thấy ID trong content",
            },
            {
                "id": "111436",
                "title": "Văn bản hợp nhất số 25/VBHN-BTC về bảo hiểm bắt buộc trách nhiệm dân sự của chủ xe cơ giới",
                "so_ky_hieu": "25/VBHN-BTC",
                "ngay_ban_hanh": "",
                "loai_van_ban": "Văn bản hợp nhất",
                "ngay_dang_cong_bao": "",
                "co_quan_ban_hanh": "Bộ Tài chính",
                "download_status": "failed",
                "download_result": "empty_or_invalid_html: HTML rỗng",
            },
            {
                "id": "109370",
                "title": "Ca lỗi converter không được phép đụng",
                "so_ky_hieu": "15/2002/TTLT/BTC-BTP",
                "ngay_ban_hanh": "14/02/2002",
                "loai_van_ban": "Thông tư liên tịch",
                "ngay_dang_cong_bao": "",
                "co_quan_ban_hanh": "Bộ Tài chính - Bộ Tư pháp",
                "download_status": "failed",
                "download_result": "conversion_error: Số ký hiệu xung đột",
            },
        ])

        _write_csv(
            self.data_dir / "docx_failures.csv",
            [
                "id", "so_ky_hieu", "title", "failure_stage", "failure_code",
                "failure_detail", "dataset_revision", "last_attempt_at", "source_html_sha256",
            ],
            [
                {
                    "id": "00201",
                    "so_ky_hieu": "12/2020/TT-BTP",
                    "title": "Thông tư số 12/2020/TT-BTP hướng dẫn thi hành án dân sự",
                    "failure_stage": "html_validation",
                    "failure_code": "empty_or_invalid_html",
                    "failure_detail": "HTML không có chữ trong body",
                    "source_html_sha256": "b" * 64,
                },
                {
                    "id": "145918",
                    "so_ky_hieu": "08/2020/TT-BTP",
                    "title": "Thông tư số 08/2020/TT-BTP sửa đổi tiêu chuẩn ngạch thi hành án dân sự",
                    "failure_stage": "html_validation",
                    "failure_code": "empty_or_invalid_html",
                    "failure_detail": "HTML không có chữ trong body",
                    "source_html_sha256": "c" * 64,
                },
                {
                    "id": "183621",
                    "so_ky_hieu": "62/2025/QĐ-UBND",
                    "title": "Quyết định số 62/2025/QĐ-UBND định mức đăng ký đất đai",
                    "failure_stage": "source_lookup",
                    "failure_code": "not_found",
                    "failure_detail": "Không tìm thấy ID trong content",
                },
                {
                    "id": "111436",
                    "so_ky_hieu": "25/VBHN-BTC",
                    "title": "Văn bản hợp nhất số 25/VBHN-BTC về bảo hiểm bắt buộc trách nhiệm dân sự của chủ xe cơ giới",
                    "failure_stage": "html_validation",
                    "failure_code": "empty_or_invalid_html",
                    "failure_detail": "HTML rỗng",
                },
                {
                    "id": "109370",
                    "so_ky_hieu": "15/2002/TTLT/BTC-BTP",
                    "title": "Ca lỗi converter không được phép đụng",
                    "failure_stage": "docx_conversion",
                    "failure_code": "conversion_error",
                    "failure_detail": "Số ký hiệu xung đột",
                },
            ],
        )
        _write_csv(
            self.root / "data" / "manifest.csv",
            ["pair_id", "lineage_id", "document_id", "role", "format", "local_path", "sha256", "review_status"],
            [],
        )

        self.catalog_db = self.root / "runtime" / "catalog" / "catalog.sqlite"
        build_catalog.build_catalog(root=self.root, output_path=self.catalog_db)

    def test_pool_filters_only_source_errors_and_rejects_conversion_error(self) -> None:
        eligible, all_cands = fetch_official_source.load_source_error_pool(
            catalog_db=self.catalog_db,
            candidates_csv=self.data_dir / "ung_vien_dan_su.csv",
            failures_csv=self.data_dir / "docx_failures.csv",
        )
        self.assertEqual(set(eligible.keys()), {"00201", "111436", "145918", "183621"})
        self.assertNotIn("109370", eligible)
        self.assertNotIn("00100", eligible)

        with self.assertRaises(ValueError):
            fetch_official_source.select_candidates(
                eligible, all_candidates=all_cands, ids=["109370"]
            )
        with self.assertRaises(ValueError):
            fetch_official_source.select_candidates(
                eligible, all_candidates=all_cands, ids=["00100"]
            )

        limited = fetch_official_source.select_candidates(
            eligible, all_candidates=all_cands, sort_mode="id", limit=2
        )
        self.assertEqual(len(limited), 2)

    def test_dry_run_makes_zero_network_calls_and_writes_nothing_by_default(self) -> None:
        def _forbidden_opener(req: urllib.request.Request, timeout: float = 10.0):
            raise AssertionError(f"Dry-run khong duoc goi mang: {req.full_url}")

        out_dir = self.root / "runtime" / "fallback-dry"
        result = fetch_official_source.run_batch(
            output_dir=out_dir,
            catalog_db=self.catalog_db,
            candidates_csv=self.data_dir / "ung_vien_dan_su.csv",
            failures_csv=self.data_dir / "docx_failures.csv",
            corpus_dir=self.corpus_dir,
            limit=3,
            dry_run=True,
            opener=_forbidden_opener,
            repo_root=self.root,
        )
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["selected_count"], 3)
        self.assertFalse(out_dir.exists())
        self.assertTrue(all(r["result_status"] == "would_fetch_official_pdf" for r in result["records"]))

    def test_rate_limiter_enforces_min_interval(self) -> None:
        now = [10.0]
        slept: list[float] = []

        def _clock() -> float:
            return now[0]

        def _sleep(seconds: float) -> None:
            slept.append(round(seconds, 4))
            now[0] += seconds

        limiter = fetch_official_source.RateLimiter(0.75, clock_fn=_clock, sleep_fn=_sleep)
        limiter.wait()
        now[0] += 0.25
        limiter.wait()
        now[0] += 1.00
        limiter.wait()
        self.assertEqual(slept, [0.5])

    def test_local_vbpl_html_and_congbao_fallback_offline(self) -> None:
        # Local HTML fixture for VBPL ID 00201 linking to a local PDF file
        vbpl_html_file = self.local_fixtures / "vbpl-00201.html"
        vbpl_html_file.write_text(
            '<html><body><a href="/files/00201.pdf">Tai PDF goc</a></body></html>',
            encoding="utf-8",
        )
        text_pdf_bytes = _build_minimal_text_pdf_bytes()
        (self.local_fixtures / "00201.pdf").write_bytes(text_pdf_bytes)

        # Fake routes completely offline using local HTML/JSON/PDF bytes
        routes: dict[str, tuple[bytes, dict[str, str]]] = {
            "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/00201": (
                vbpl_html_file.read_bytes(),
                {"content-type": "text/html; charset=utf-8"},
            ),
            "https://vbpl-bientap-gateway.moj.gov.vn/files/00201.pdf": (
                text_pdf_bytes,
                {"content-type": "application/pdf"},
            ),
            # 145918: VBPL has no PDF, falls back to Cong bao JSON -> PDF
            "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/145918": (
                json.dumps({"data": {"id": "145918", "docNum": "08/2020/TT-BTP", "hasOriginalPdf": False}}).encode("utf-8"),
                {"content-type": "application/json"},
            ),
            # 183621: Neither VBPL nor Cong bao has a PDF
            "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/183621": (
                json.dumps({"data": {"id": "183621", "docNum": "62/2025/QĐ-UBND", "hasOriginalPdf": False}}).encode("utf-8"),
                {"content-type": "application/json"},
            ),
            # 111436: VBPL missing PDF, Cong bao has same number 25/VBHN-BTC from 2022 about invoices -> MUST REJECT mismatch!
            "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/111436": (
                json.dumps({"data": {"id": "111436", "docNum": "25/VBHN-BTC", "hasOriginalPdf": False}}).encode("utf-8"),
                {"content-type": "application/json"},
            ),
            "https://congbaocdn.chinhphu.vn/files/08-2020-tt-btp.pdf": (
                text_pdf_bytes,
                {"content-type": "application/pdf"},
            ),
        }

        def _offline_opener(req: urllib.request.Request, timeout: float = 20.0):
            url = req.full_url
            if url == fetch_official_source.CONGBAO_SEARCH_API_URL:
                payload = json.loads((req.data or b"{}").decode("utf-8"))
                q = payload.get("query")
                if q == "08/2020/TT-BTP":
                    resp = {
                        "total": 1,
                        "data": [{
                            "so_ky_hieu": "08/2020/TT-BTP",
                            "tieu_de": "08/2020/TT-BTP",
                            "trich_yeu": "Sửa đổi tiêu chuẩn ngạch thi hành án dân sự",
                            "ngay_ban_hanh": "2020-12-28T00:00:00",
                            "danh_sach_tep_van_ban": [{
                                "duong_dan": "https://congbaocdn.chinhphu.vn/files/08-2020-tt-btp.pdf",
                                "file_extension": "pdf",
                            }],
                        }],
                    }
                elif q == "25/VBHN-BTC":
                    resp = {
                        "total": 1,
                        "data": [{
                            "so_ky_hieu": "25/VBHN-BTC",
                            "tieu_de": "25/VBHN-BTC",
                            "trich_yeu": "Hợp nhất Nghị định quy định về hóa đơn, chứng từ",
                            "ngay_ban_hanh": "2022-10-24T00:00:00",
                            "danh_sach_tep_van_ban": [{
                                "duong_dan": "https://congbaocdn.chinhphu.vn/files/wrong-2022-invoice.pdf",
                                "file_extension": "pdf",
                            }],
                        }],
                    }
                else:
                    resp = {"total": 0, "data": []}
                return json.dumps(resp).encode("utf-8"), {"content-type": "application/json"}, url
            if url in routes:
                body, hdrs = routes[url]
                return body, hdrs, url
            raise urllib.error.HTTPError(url, 404, "Not Found", hdrs=None, fp=None)

        def _fake_convert(input_path, output_path=None, from_docx=False, kind="base", remove_page_numbers=True,
                          document_number=None, output_dir=None):
            target = Path(output_path)
            doc = Document()
            doc.add_paragraph(f"Số: {document_number}")
            doc.add_paragraph("Điều 1. Nội dung khôi phục từ PDF mẫu cục bộ.")
            doc.save(target)
            report_path = target.with_suffix(".report.json")
            norm = fetch_official_source.normalize_document_number(document_number)
            report_path.write_text(
                json.dumps({
                    "document_number": norm,
                    "document_number_evidence": [
                        {"raw_value": document_number, "value": norm, "source": "provided_metadata", "status": "unchanged"}
                    ],
                }, ensure_ascii=False),
                encoding="utf-8",
            )
            return target.resolve(), report_path.resolve()

        out_dir = self.root / "runtime" / "fallback-batch-test"
        now = [0.0]
        limiter = fetch_official_source.RateLimiter(
            0.5, clock_fn=lambda: now[0], sleep_fn=lambda s: now.__setitem__(0, now[0] + s)
        )

        with (
            patch.object(fetch_official_source, "preflight_pdf", return_value=None),
            patch.object(fetch_official_source, "inspect_pdf", return_value=(set(), [])),
            patch.object(fetch_official_source, "convert_pdf_to_docx", side_effect=_fake_convert),
        ):
            summary = fetch_official_source.run_batch(
                output_dir=out_dir,
                catalog_db=self.catalog_db,
                candidates_csv=self.data_dir / "ung_vien_dan_su.csv",
                failures_csv=self.data_dir / "docx_failures.csv",
                corpus_dir=self.corpus_dir,
                ids=["00201", "145918", "183621", "111436"],
                opener=_offline_opener,
                limiter=limiter,
                repo_root=self.root,
            )

        self.assertEqual(summary["selected_count"], 4)
        self.assertEqual(summary["converted_count"], 2)
        self.assertGreater(len(limiter.wait_events), 0)

        by_id = {r["id"]: r for r in summary["records"]}
        self.assertEqual(by_id["00201"]["result_status"], "converted")
        self.assertEqual(by_id["00201"]["source_provider"], "vbpl")
        self.assertEqual(len(by_id["00201"]["pdf_sha256"]), 64)
        self.assertEqual(len(by_id["00201"]["docx_sha256"]), 64)
        self.assertEqual(by_id["00201"]["review_status"], "PENDING_REVIEW")

        self.assertEqual(by_id["145918"]["result_status"], "converted")
        self.assertEqual(by_id["145918"]["source_provider"], "congbao")

        self.assertEqual(by_id["183621"]["result_status"], "no_official_pdf")
        self.assertEqual(by_id["111436"]["result_status"], "no_official_pdf")
        self.assertIn("khong khop ngay ban hanh/trich yeu", by_id["111436"]["reason"])

        # Re-running on same output_dir refuses to overwrite existing DOCX
        with (
            patch.object(fetch_official_source, "preflight_pdf", return_value=None),
            patch.object(fetch_official_source, "inspect_pdf", return_value=(set(), [])),
            patch.object(fetch_official_source, "convert_pdf_to_docx", side_effect=_fake_convert),
        ):
            rerun = fetch_official_source.run_batch(
                output_dir=out_dir,
                catalog_db=self.catalog_db,
                candidates_csv=self.data_dir / "ung_vien_dan_su.csv",
                failures_csv=self.data_dir / "docx_failures.csv",
                corpus_dir=self.corpus_dir,
                ids=["00201"],
                opener=_offline_opener,
                limiter=limiter,
                repo_root=self.root,
            )
        self.assertEqual(rerun["records"][0]["result_status"], "skipped_existing_output")

    def test_real_pdf_preflight_and_pdf_to_docx_offline(self) -> None:
        if pymupdf is None or pdf2docx is None:
            self.skipTest("optional PyMuPDF / pdf2docx not installed")

        # 1. Text-layer PDF generated locally -> converts to readable DOCX
        text_pdf_path = self.local_fixtures / "text_sample.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((50, 72), "BO TU PHAP\nSo: 12/2020/TT-BTP\nDieu 1. Quy dinh ve thi hanh an dan su.")
            pdf.save(text_pdf_path)

        # 2. Scanned image-only PDF generated locally -> rejected with pdf_scan_unsupported (no OCR!)
        scan_pdf_path = self.local_fixtures / "scan_sample.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_image(page.rect, stream=b"P6\n1 1\n255\n\x80\x80\x80")
            pdf.save(scan_pdf_path)

        routes = {
            "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/00201": (
                b'<html><body><a href="https://local.test/text_sample.pdf">PDF</a></body></html>',
                {"content-type": "text/html"},
            ),
            "https://local.test/text_sample.pdf": (
                text_pdf_path.read_bytes(),
                {"content-type": "application/pdf"},
            ),
            "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/145918": (
                b'<html><body><a href="https://local.test/scan_sample.pdf">Scan PDF</a></body></html>',
                {"content-type": "text/html"},
            ),
            "https://local.test/scan_sample.pdf": (
                scan_pdf_path.read_bytes(),
                {"content-type": "application/pdf"},
            ),
        }

        def _opener(req: urllib.request.Request, timeout: float = 20.0):
            if req.full_url in routes:
                b, h = routes[req.full_url]
                return b, h, req.full_url
            return b'{"total": 0, "data": []}', {"content-type": "application/json"}, req.full_url

        out_dir = self.root / "runtime" / "real-pdf-test"
        summary = fetch_official_source.run_batch(
            output_dir=out_dir,
            catalog_db=self.catalog_db,
            candidates_csv=self.data_dir / "ung_vien_dan_su.csv",
            failures_csv=self.data_dir / "docx_failures.csv",
            corpus_dir=self.corpus_dir,
            ids=["00201", "145918"],
            min_interval=0.0,
            opener=_opener,
            repo_root=self.root,
        )
        by_id = {r["id"]: r for r in summary["records"]}
        self.assertEqual(by_id["00201"]["result_status"], "converted")
        self.assertTrue((self.root / by_id["00201"]["docx_path"]).is_file())
        self.assertEqual(by_id["145918"]["result_status"], "pdf_scan_unsupported")
        self.assertEqual(by_id["145918"]["docx_path"], "")

    def test_congbao_timezone_date_offset_and_stamp_only_scan_rejection(self) -> None:
        # 1-day UTC+7 offset matches when title matches, but rejects when title differs
        cand = {
            "so_ky_hieu": "4645/VBHN-BTP",
            "ngay_ban_hanh": "19/12/2015",
            "title": "Văn bản hợp nhất số 4645/VBHN-BTP Hướng dẫn thực hiện quản lý nhà nước về công tác bồi thường trong hoạt động thi hành án dân sự",
        }
        good_hit = {
            "so_ky_hieu": "4645/VBHN-BTP",
            "ngay_ban_hanh": "2015-12-18T00:00:00",
            "tieu_de": "4645/VBHN-BTP",
            "trich_yeu": "hợp nhất Thông tư liên tịch hướng dẫn thực hiện quản lý nhà nước về công tác bồi thường trong hoạt động thi hành án dân sự",
        }
        bad_hit = {
            "so_ky_hieu": "4645/VBHN-BTP",
            "ngay_ban_hanh": "2015-12-18T00:00:00",
            "tieu_de": "4645/VBHN-BTP",
            "trich_yeu": "quy định về hóa đơn chứng từ điện tử trong lĩnh vực thuế hải quan",
        }
        self.assertTrue(fetch_official_source._match_congbao_item(cand, good_hit))
        self.assertFalse(fetch_official_source._match_congbao_item(cand, bad_hit))


if __name__ == "__main__":
    unittest.main()
