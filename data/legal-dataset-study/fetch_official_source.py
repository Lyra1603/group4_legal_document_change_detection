"""Khoi phuc van ban bi thieu do nguon HTML (empty_or_invalid_html, not_found) tu PDF chinh thuc.

Chi doc danh sach 335 ID loi nguon tu catalog SQLite (DATA-A1) hoac CSV ung vien + docx_failures.csv.
Tra cuu PDF chinh thuc tren VBPL theo ItemID va Cong bao khi phu hop; kiem tra lop chu bang
preflight_pdf/inspect_pdf (khong OCR PDF scan) roi chuyen bang pdf_to_docx.py vao thu muc runtime.
Khong ghi de DOCX, khong sua kho chinh lightrag/, khong sua CSV ung vien va khong dung 64 ca conversion_error.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from datetime import date, datetime, timezone
import hashlib
import html as html_lib
import json
import os
from pathlib import Path
import re
import sqlite3
import ssl
import sys
import time
from typing import Callable
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.document_processing.document_number import (
    dataset_docx_filename,
    is_missing_document_number,
    normalize_document_number,
)
from backend.app.document_processing.pdf_to_docx import (
    MAX_PDF_BYTES,
    PdfInputError,
    convert_pdf_to_docx,
    inspect_pdf,
    preflight_pdf,
)


def _docx_text(path: Path) -> tuple[str, int]:
    with zipfile.ZipFile(path) as archive:
        xml_bytes = archive.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for elem in root.iter():
        if elem.tag.rsplit("}", 1)[-1] == "p":
            texts = [child.text for child in elem.iter() if child.tag.rsplit("}", 1)[-1] == "t" and child.text]
            line = "".join(texts).strip()
            if line:
                paragraphs.append(line)
    return "\n".join(paragraphs), len(paragraphs)

DATASET = "th1nhng0/vietnamese-legal-documents"
REVISION = "8977887f17be2defae4c5171d55562e1cde7d695"
CONVERTER_NAME = "backend.app.document_processing.pdf_to_docx"
SOURCE_ERROR_CODES = ("empty_or_invalid_html", "not_found")

DEFAULT_CATALOG_DB = REPO_ROOT / "runtime" / "catalog" / "catalog.sqlite"
DEFAULT_DATA_DIR = SCRIPT_DIR / "data"
DEFAULT_CANDIDATES_CSV = DEFAULT_DATA_DIR / "ung_vien_dan_su.csv"
DEFAULT_FAILURES_CSV = DEFAULT_DATA_DIR / "docx_failures.csv"
DEFAULT_RELATION_QUEUE_CSV = DEFAULT_DATA_DIR / "relation_queue.csv"
DEFAULT_CORPUS_DIR = DEFAULT_DATA_DIR / "lightrag"

VBPL_GATEWAY_DOC_URL = "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/{doc_id}"
VBPL_MINIO_DOWNLOAD_URL = (
    "https://vbpl-bientap-gateway.moj.gov.vn/api/qtdc/public/doc/minio/buckets/vbpl/{doc_id}/{filename}/download"
)
VBPL_ATTACHMENT_FALLBACK_URL = "https://vbpl.vn/FileData/TW/Lists/vbpq/Attachments/{doc_id}/{filename}"
VBPL_PAGE_URL = "https://vbpl.vn/van-ban/chi-tiet/{doc_id}"

CONGBAO_SEARCH_API_URL = "https://api-searchcongbao.chinhphu.vn/search/van-ban"
CONGBAO_SEARCH_PAGE_URL = "https://congbao.chinhphu.vn/tim-kiem-van-ban.htm?keyword={keyword}"
CONGBAO_BASE_URL = "https://congbao.chinhphu.vn"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) PoCS-OfficialSourceFallback/1.0"

FALLBACK_COLUMNS = (
    "id",
    "so_ky_hieu",
    "resolved_document_number",
    "original_failure_code",
    "source_provider",
    "source_page_url",
    "source_file_url",
    "pdf_path",
    "pdf_sha256",
    "docx_path",
    "docx_sha256",
    "downloaded_at",
    "converter",
    "result_status",
    "reason",
    "review_status",
)

_STOPWORDS = frozenset({
    "van", "ban", "hop", "nhat", "so", "nghi", "dinh", "thong", "tu", "quyet",
    "chi", "thi", "cua", "ve", "viec", "quy", "chi", "tiet", "va", "huong",
    "dan", "thi", "hanh", "mot", "dieu", "luat", "bo", "chinh", "phu", "ubnd",
    "hdnd", "tinh", "thanh", "pho", "trung", "uong", "ngay", "thang", "nam",
})


class RateLimiter:
    """Enforce a minimum interval between outbound HTTP requests."""

    def __init__(
        self,
        min_interval: float = 0.6,
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if min_interval < 0:
            raise ValueError("min_interval phai >= 0")
        self.min_interval = float(min_interval)
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._last_call: float | None = None
        self.wait_events: list[float] = []

    def wait(self) -> None:
        now = self._clock()
        if self._last_call is not None and self.min_interval > 0:
            elapsed = now - self._last_call
            remaining = self.min_interval - elapsed
            if remaining > 0:
                self.wait_events.append(remaining)
                self._sleep(remaining)
                now = self._clock()
        self._last_call = now


def make_ssl_context() -> ssl.SSLContext:
    """Create a verifying SSL context including Windows intermediate CAs when available."""
    ctx = ssl.create_default_context()
    if hasattr(ssl, "enum_certificates"):
        for store in ("ROOT", "CA"):
            try:
                certs = ssl.enum_certificates(store)
            except OSError:
                continue
            for cert_bytes, encoding, _ in certs:
                if encoding == "x509_asn":
                    try:
                        ctx.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(cert_bytes))
                    except ssl.SSLError:
                        pass
    return ctx


def make_default_opener(ctx: ssl.SSLContext | None = None) -> Callable[[urllib.request.Request, float], tuple[bytes, dict[str, str], str]]:
    ssl_ctx = ctx or make_ssl_context()

    def _open(req: urllib.request.Request, timeout: float = 25.0) -> tuple[bytes, dict[str, str], str]:
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=timeout, context=ssl_ctx) as resp:
                    payload = resp.read(MAX_PDF_BYTES + 2)
                    headers = {k.lower(): v for k, v in resp.headers.items()}
                    return payload, headers, resp.geturl()
            except urllib.error.HTTPError:
                raise
            except (urllib.error.URLError, TimeoutError, OSError):
                if attempt == 1:
                    raise
                time.sleep(0.8)
        raise RuntimeError("unreachable")

    return _open


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            return []
        return [
            {str(k): ("" if v is None else str(v)) for k, v in row.items() if k is not None}
            for row in reader
        ]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _rel_posix(path: Path, root: Path = REPO_ROOT) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(os.path.relpath(path.resolve(), root.resolve())).as_posix()


def parse_iso_date(raw: str | None) -> str:
    """Normalize DD/MM/YYYY or YYYY-MM-DD(THH:MM:SS) to YYYY-MM-DD, or '' if absent."""
    if not raw:
        return ""
    text = raw.strip()
    m_iso = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s]|$)", text)
    if m_iso:
        return f"{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}"
    m_vn = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", text)
    if m_vn:
        day, month, year = int(m_vn.group(1)), int(m_vn.group(2)), int(m_vn.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            return f"{year:04d}-{month:02d}-{day:02d}"
    return ""


def _extract_year(raw_date: str | None, so_ky_hieu: str | None = "") -> int:
    iso = parse_iso_date(raw_date)
    if iso:
        return int(iso[:4])
    m = re.search(r"/(19\d{2}|20\d{2})/", so_ky_hieu or "")
    if m:
        return int(m.group(1))
    return 0


def _ascii_tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    folded = unicodedata.normalize("NFD", text.casefold()).replace("đ", "d")
    stripped = "".join(ch for ch in folded if unicodedata.category(ch) != "Mn")
    words = {w for w in re.findall(r"[a-z0-9]{2,}", stripped) if not w.isdigit() and w not in _STOPWORDS}
    return words


def title_similarity(expected_title: str | None, candidate_summary: str | None) -> float:
    left = _ascii_tokens(expected_title)
    right = _ascii_tokens(candidate_summary)
    if not left or not right:
        return 0.0
    overlap = len(left & right)
    return overlap / min(len(left), len(right))


def same_normalized_number(left: str | None, right: str | None) -> bool:
    if is_missing_document_number(left) or is_missing_document_number(right):
        return False
    try:
        return normalize_document_number(str(left)) == normalize_document_number(str(right))
    except ValueError:
        return False


def load_source_error_pool(
    *,
    catalog_db: Path | None = DEFAULT_CATALOG_DB,
    candidates_csv: Path = DEFAULT_CANDIDATES_CSV,
    failures_csv: Path = DEFAULT_FAILURES_CSV,
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Return (eligible_335_by_id, all_candidate_rows_by_id) without mutating inputs."""
    candidate_rows = _read_csv_rows(candidates_csv)
    if not candidate_rows:
        raise FileNotFoundError(f"Khong tim thay hoac rong CSV ung vien: {candidates_csv}")
    all_candidates = {str(r["id"]): dict(r) for r in candidate_rows if r.get("id")}

    eligible: dict[str, dict[str, str]] = {}
    if catalog_db is not None and Path(catalog_db).is_file():
        conn = sqlite3.connect(str(catalog_db))
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                """
                SELECT id, title, so_ky_hieu, ngay_ban_hanh, loai_van_ban,
                       ngay_dang_cong_bao, co_quan_ban_hanh, download_status,
                       failure_code, failure_detail, download_priority
                FROM documents
                WHERE failure_code IN ('empty_or_invalid_html', 'not_found')
                  AND COALESCE(download_status, '') != 'success'
                ORDER BY id
                """
            ).fetchall()
        finally:
            conn.close()
        for row in rows:
            doc_id = str(row["id"])
            base = dict(all_candidates.get(doc_id, {}))
            for key in row.keys():
                if row[key] is not None and (key not in base or key in ("failure_code", "failure_detail", "download_priority")):
                    base[key] = str(row[key])
            eligible[doc_id] = base
    else:
        failures_by_id = {str(r["id"]): r for r in _read_csv_rows(failures_csv) if r.get("id")}
        for doc_id, base in all_candidates.items():
            if base.get("download_status") == "success":
                continue
            fail = failures_by_id.get(doc_id, {})
            code = fail.get("failure_code") or base.get("download_result", "").partition(":")[0].strip()
            detail = fail.get("failure_detail") or base.get("download_result", "").partition(":")[2].strip()
            if code in SOURCE_ERROR_CODES:
                merged = dict(base)
                merged["failure_code"] = code
                merged["failure_detail"] = detail
                eligible[doc_id] = merged

    return eligible, all_candidates


def select_candidates(
    eligible: dict[str, dict[str, str]],
    *,
    all_candidates: dict[str, dict[str, str]] | None = None,
    ids: list[str] | None = None,
    sort_mode: str = "recoverable",
    offset: int = 0,
    limit: int | None = None,
    relation_queue_csv: Path | None = DEFAULT_RELATION_QUEUE_CSV,
) -> list[dict[str, str]]:
    if offset < 0:
        raise ValueError("offset phai >= 0")
    if limit is not None and limit <= 0:
        raise ValueError("limit phai la so nguyen duong")

    if ids:
        selected = []
        seen: set[str] = set()
        for raw_id in ids:
            doc_id = str(raw_id).strip()
            if doc_id in seen:
                continue
            seen.add(doc_id)
            if doc_id not in eligible:
                other = (all_candidates or {}).get(doc_id)
                if other is not None:
                    status = other.get("download_status", "")
                    detail = other.get("download_result", "")
                    raise ValueError(
                        f"ID {doc_id!r} khong thuoc 335 ID loi nguon (status={status!r}, result={detail!r})."
                    )
                raise ValueError(f"ID {doc_id!r} khong co trong danh sach 335 ID loi nguon.")
            selected.append(eligible[doc_id])
        if offset:
            selected = selected[offset:]
        return selected[:limit] if limit is not None else selected

    relation_ids: set[str] = set()
    if relation_queue_csv is not None and Path(relation_queue_csv).is_file():
        relation_ids = {str(r["id"]) for r in _read_csv_rows(relation_queue_csv) if r.get("id")}

    items = list(eligible.values())
    if sort_mode == "id":
        items.sort(key=lambda r: (r.get("failure_code", ""), r["id"]))
    elif sort_mode == "recoverable":
        priority_rank = {"high": 0, "medium": 1, "low": 2}
        central_types = {"Nghị định", "Thông tư", "Thông tư liên tịch"}

        def _is_provincial(row: dict[str, str]) -> bool:
            num = (row.get("so_ky_hieu") or "").upper()
            agency = (row.get("co_quan_ban_hanh") or "").upper()
            markers = ("UBND", "HĐND", "HDND", "CT-UB", "QĐ-UB")
            return any(m in num or m in agency for m in markers)

        def _rank(row: dict[str, str]) -> tuple:
            doc_id = row["id"]
            fcode = row.get("failure_code", "")
            num = (row.get("so_ky_hieu") or "").upper()
            loai = (row.get("loai_van_ban") or "").strip()
            year = _extract_year(row.get("ngay_ban_hanh"), row.get("so_ky_hieu"))
            provincial = _is_provincial(row)
            is_central_norm = (not provincial) and (loai in central_types) and ("VBHN" not in num)
            high_text_vbhn = any(tag in num for tag in ("VBHN-BTC", "VBHN-BKHCN", "VBHN-BTNMT", "VBHN-BXD"))
            in_rel = doc_id in relation_ids
            prio = priority_rank.get((row.get("download_priority") or "").strip().lower(), 3)
            # Prioritize born-digital central norms, high-text-layer VBHN agencies, and 2023-2025 electronic decisions.
            if fcode != "empty_or_invalid_html":
                tier = 5
            elif not doc_id.isdigit():
                tier = 6
            elif is_central_norm and year >= 2015:
                tier = 0
            elif (
                (not provincial and high_text_vbhn and year >= 2019)
                or (loai == "Quyết định" and year == 2023)
                or (not provincial and year >= 2025 and "VBHN-BTP" not in num and "VBHN-NHNN" not in num)
            ):
                tier = 1
            elif not provincial and high_text_vbhn:
                tier = 2
            elif year >= 2023 and loai != "Văn bản hợp nhất":
                tier = 3
            else:
                tier = 4
            return (
                tier,
                -year,
                prio,
                0 if in_rel else 1,
                doc_id,
            )

        items.sort(key=_rank)
    else:
        raise ValueError(f"Che do sap xep khong ho tro: {sort_mode!r}")

    if offset:
        items = items[offset:]
    if limit is not None:
        items = items[:limit]
    return items


def _extract_html_pdf_links(raw_html: str, base_url: str) -> list[str]:
    links: list[str] = []
    for match in re.finditer(r'href=["\']([^"\']+)["\']', raw_html, flags=re.I):
        href = html_lib.unescape(match.group(1).strip())
        if not href or href.startswith(("javascript:", "#")):
            continue
        lower = href.lower()
        if ".pdf" in lower or "tai-ve-van-ban" in lower or "/download" in lower:
            full_url = urllib.parse.urljoin(base_url, href)
            if "tai-ve-van-ban" in lower and "format=pdf" not in lower:
                sep = "&" if "?" in full_url else "?"
                full_url = f"{full_url}{sep}format=pdf"
            if full_url not in links:
                links.append(full_url)
    return links


def discover_vbpl_pdf_urls(
    row: dict[str, str],
    opener: Callable[[urllib.request.Request, float], tuple[bytes, dict[str, str], str]],
    limiter: RateLimiter,
    *,
    gateway_url_template: str = VBPL_GATEWAY_DOC_URL,
    minio_url_template: str = VBPL_MINIO_DOWNLOAD_URL,
    attachment_url_template: str = VBPL_ATTACHMENT_FALLBACK_URL,
    page_url_template: str = VBPL_PAGE_URL,
) -> tuple[str, list[str], str | None]:
    """Return (source_page_url, candidate_pdf_urls, error_reason_if_any)."""
    doc_id = row["id"]
    encoded_id = urllib.parse.quote(doc_id, safe="")
    page_url = page_url_template.format(doc_id=encoded_id)
    meta_url = gateway_url_template.format(doc_id=encoded_id)

    limiter.wait()
    req = urllib.request.Request(
        meta_url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/html,*/*"},
    )
    try:
        payload, headers, final_url = opener(req, 20.0)
    except urllib.error.HTTPError as exc:
        return page_url, [], f"VBPL HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return page_url, [], f"VBPL loi ket noi: {exc}"

    text = payload.decode("utf-8", errors="replace").lstrip()
    ctype = headers.get("content-type", "").lower()
    if "json" in ctype or text.startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError as exc:
            return page_url, [], f"VBPL JSON khong hop le: {exc}"
        data = obj.get("data") if isinstance(obj, dict) else None
        if not isinstance(data, dict) or not data:
            return page_url, [], "VBPL khong co ban ghi data cho ItemID nay"
        remote_id = str(data.get("id", "")).strip()
        if remote_id and remote_id != doc_id:
            return page_url, [], f"identity_mismatch: VBPL tra id={remote_id!r} khac {doc_id!r}"
        remote_num = (data.get("docNum") or "").strip()
        expected_num = (row.get("so_ky_hieu") or "").strip()
        if (
            remote_num
            and expected_num
            and not is_missing_document_number(remote_num)
            and not is_missing_document_number(expected_num)
        ):
            try:
                norm_remote = normalize_document_number(remote_num)
                norm_expected = normalize_document_number(expected_num)
                if norm_remote != norm_expected:
                    return (
                        page_url,
                        [],
                        f"identity_mismatch: VBPL docNum={remote_num!r} khong khop metadata {expected_num!r}",
                    )
            except ValueError:
                pass
        pdf_urls: list[str] = []
        fname = (data.get("documentContentFileName") or "").strip()
        if fname and fname.lower().endswith(".pdf"):
            enc_fname = urllib.parse.quote(fname, safe="")
            pdf_urls.append(minio_url_template.format(doc_id=encoded_id, filename=enc_fname))
        for rel in data.get("documentRelatedList") or []:
            if not isinstance(rel, dict):
                continue
            rel_type = str(rel.get("relatedType") or "").upper()
            rel_file = str(rel.get("fileName") or "").strip()
            if rel_file.lower().endswith(".pdf") and rel_type not in {"APPENDIX"}:
                enc_rel = urllib.parse.quote(rel_file, safe="")
                candidate_url = minio_url_template.format(doc_id=encoded_id, filename=enc_rel)
                if candidate_url not in pdf_urls:
                    pdf_urls.append(candidate_url)
        if not pdf_urls:
            doc_only = (data.get("documentContentFileDocName") or "").strip()
            if doc_only:
                return page_url, [], f"VBPL chi dinh kem tep {doc_only!r}, khong co PDF"
            return page_url, [], "VBPL khong co tep PDF dinh kem"
        return page_url, pdf_urls, None

    # HTML response fallback (supports local HTML fixtures and classic VBPL HTML pages)
    pdf_links = _extract_html_pdf_links(text, final_url or meta_url)
    if not pdf_links:
        return final_url or page_url, [], "Trang VBPL khong co lien ket PDF"
    return final_url or page_url, pdf_links, None


def _match_congbao_item(row: dict[str, str], item: dict) -> bool:
    expected_num = (row.get("so_ky_hieu") or "").strip()
    hit_num = str(item.get("so_ky_hieu") or item.get("tieu_de") or "").strip()
    if not same_normalized_number(expected_num, hit_num):
        return False

    summary = f"{item.get('tieu_de') or ''} {item.get('trich_yeu') or ''}".strip()
    sim = title_similarity(row.get("title"), summary)
    cand_date = parse_iso_date(row.get("ngay_ban_hanh"))
    hit_date = parse_iso_date(str(item.get("ngay_ban_hanh") or ""))
    if cand_date and hit_date:
        if cand_date == hit_date:
            return True
        try:
            delta_days = abs((date.fromisoformat(cand_date) - date.fromisoformat(hit_date)).days)
        except ValueError:
            return False
        # Allow <= 2 days UTC+7/gazette-signing offset only when title strongly matches.
        return delta_days <= 2 and sim >= 0.5

    # When issuance date is missing on either side (common for VBHN without year),
    # require strong lexical overlap between title and trich_yeu/tieu_de.
    return sim >= 0.5


def discover_congbao_pdf_urls(
    row: dict[str, str],
    opener: Callable[[urllib.request.Request, float], tuple[bytes, dict[str, str], str]],
    limiter: RateLimiter,
    *,
    search_api_url: str = CONGBAO_SEARCH_API_URL,
    search_page_url_template: str = CONGBAO_SEARCH_PAGE_URL,
) -> tuple[str, list[str], str | None]:
    """Search Cong bao by so_ky_hieu and verify issuance date / title before returning PDF URLs."""
    so_ky_hieu = (row.get("so_ky_hieu") or "").strip()
    if is_missing_document_number(so_ky_hieu):
        return "", [], "Khong co so_ky_hieu de tra cuu Cong bao"

    search_page = search_page_url_template.format(keyword=urllib.parse.quote(so_ky_hieu, safe=""))
    limiter.wait()
    body = json.dumps({"filters": {}, "page": 1, "page_size": 30, "query": so_ky_hieu}).encode("utf-8")
    req = urllib.request.Request(
        search_api_url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json,text/html,*/*",
            "Origin": CONGBAO_BASE_URL,
            "Referer": CONGBAO_BASE_URL + "/",
        },
        method="POST",
    )
    try:
        payload, headers, final_url = opener(req, 20.0)
    except urllib.error.HTTPError as exc:
        return search_page, [], f"Cong bao HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return search_page, [], f"Cong bao loi ket noi: {exc}"

    text = payload.decode("utf-8", errors="replace").lstrip()
    ctype = headers.get("content-type", "").lower()
    if "json" in ctype or text.startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError as exc:
            return search_page, [], f"Cong bao JSON khong hop le: {exc}"
        items = obj.get("data") if isinstance(obj, dict) else None
        if not isinstance(items, list) or not items:
            return search_page, [], "Cong bao khong tim thay van ban"

        saw_same_number = False
        for raw_item in items:
            item = raw_item.get("data") if isinstance(raw_item, dict) and isinstance(raw_item.get("data"), dict) else raw_item
            if not isinstance(item, dict):
                continue
            if same_normalized_number(so_ky_hieu, str(item.get("so_ky_hieu") or "")):
                saw_same_number = True
            if not _match_congbao_item(row, item):
                continue
            files = item.get("danh_sach_tep_van_ban") or []
            pdf_urls: list[str] = []
            for fentry in files:
                if not isinstance(fentry, dict):
                    continue
                furl = str(fentry.get("duong_dan") or "").strip()
                fext = str(fentry.get("file_extension") or "").strip().lower()
                if not furl:
                    continue
                if fext.endswith("pdf") or furl.lower().endswith("pdf"):
                    full_furl = urllib.parse.urljoin(CONGBAO_BASE_URL, furl)
                    if full_furl not in pdf_urls:
                        pdf_urls.append(full_furl)
            page_url = search_page
            ky_list = item.get("danh_sach_ky_cong_bao")
            if isinstance(ky_list, list) and ky_list and isinstance(ky_list[0], dict):
                rel_link = str(ky_list[0].get("duong_dan") or ky_list[0].get("url") or "").strip()
                if rel_link:
                    page_url = urllib.parse.urljoin(CONGBAO_BASE_URL, rel_link)
            if pdf_urls:
                return page_url, pdf_urls, None
        if saw_same_number:
            return search_page, [], "Cong bao co van ban cung so hieu nhung khong khop ngay ban hanh/trich yeu"
        return search_page, [], "Cong bao khong co ket qua khop so_ky_hieu"

    # HTML search/detail fixture fallback
    pdf_links = _extract_html_pdf_links(text, final_url or search_page)
    if pdf_links:
        return final_url or search_page, pdf_links, None
    return final_url or search_page, [], "Trang Cong bao khong co lien ket PDF"


def _download_and_convert_pdf(
    *,
    provider: str,
    page_url: str,
    pdf_urls: list[str],
    row: dict[str, str],
    pdf_dir: Path,
    docx_dir: Path,
    corpus_dir: Path,
    opener: Callable[[urllib.request.Request, float], tuple[bytes, dict[str, str], str]],
    limiter: RateLimiter,
    repo_root: Path,
) -> dict[str, str]:
    doc_id = row["id"]
    so_ky_hieu = (row.get("so_ky_hieu") or "").strip()
    last_failure: dict[str, str] | None = None

    # Refuse overwriting if live corpus already has a file for this ID.
    installed = sorted(corpus_dir.glob(f"*-{doc_id}.docx")) if corpus_dir.is_dir() else []
    if installed:
        return {
            "result_status": "skipped_existing_corpus",
            "reason": f"Kho chinh da co tep {installed[0].name}; khong ghi de.",
            "source_provider": provider,
            "source_page_url": page_url,
            "source_file_url": "",
            "pdf_path": "",
            "pdf_sha256": "",
            "docx_path": "",
            "docx_sha256": "",
            "resolved_document_number": "",
            "document_number_evidence": "",
            "downloaded_at": "",
            "converter": "",
            "review_status": "SKIPPED_EXISTING",
        }

    existing_staged = sorted(docx_dir.glob(f"*-{doc_id}.docx")) if docx_dir.is_dir() else []
    if existing_staged:
        return {
            "result_status": "skipped_existing_output",
            "reason": f"Thu muc dau ra da co tep {existing_staged[0].name}; khong ghi de.",
            "source_provider": provider,
            "source_page_url": page_url,
            "source_file_url": "",
            "pdf_path": "",
            "pdf_sha256": "",
            "docx_path": _rel_posix(existing_staged[0], repo_root),
            "docx_sha256": _sha256_file(existing_staged[0]),
            "resolved_document_number": "",
            "document_number_evidence": "",
            "downloaded_at": "",
            "converter": "",
            "review_status": "SKIPPED_EXISTING",
        }

    for index, pdf_url in enumerate(pdf_urls):
        limiter.wait()
        req = urllib.request.Request(
            pdf_url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/pdf,application/octet-stream,*/*"},
        )
        try:
            raw_pdf, _, final_file_url = opener(req, 35.0)
        except urllib.error.HTTPError as exc:
            last_failure = {
                "result_status": "download_error",
                "reason": f"{provider}: HTTP {exc.code} khi tai PDF",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": pdf_url,
                "pdf_path": "",
                "pdf_sha256": "",
            }
            continue
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_failure = {
                "result_status": "download_error",
                "reason": f"{provider}: loi tai PDF ({exc})",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": pdf_url,
                "pdf_path": "",
                "pdf_sha256": "",
            }
            continue

        downloaded_at = datetime.now(timezone.utc).isoformat()
        if len(raw_pdf) > MAX_PDF_BYTES:
            last_failure = {
                "result_status": "pdf_too_large",
                "reason": f"{provider}: PDF vuot gioi han 20 MiB",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": "",
                "pdf_sha256": "",
                "downloaded_at": downloaded_at,
            }
            continue

        if not raw_pdf.startswith(b"%PDF-"):
            last_failure = {
                "result_status": "not_a_pdf",
                "reason": f"{provider}: phan hoi khong co header %PDF-",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": "",
                "pdf_sha256": "",
                "downloaded_at": downloaded_at,
            }
            continue

        pdf_dir.mkdir(parents=True, exist_ok=True)
        suffix = f"-{index + 1}" if index > 0 else ""
        pdf_path = pdf_dir / f"{provider}-{doc_id}{suffix}.pdf"
        if pdf_path.exists():
            return {
                "result_status": "skipped_existing_output",
                "reason": f"PDF dau ra da ton tai: {pdf_path.name}; khong ghi de.",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": _rel_posix(pdf_path, repo_root),
                "pdf_sha256": _sha256_file(pdf_path),
                "docx_path": "",
                "docx_sha256": "",
                "resolved_document_number": "",
                "document_number_evidence": "",
                "downloaded_at": downloaded_at,
                "converter": "",
                "review_status": "SKIPPED_EXISTING",
            }
        with pdf_path.open("xb") as handle:
            handle.write(raw_pdf)
        pdf_sha = _sha256_bytes(raw_pdf)
        rel_pdf = _rel_posix(pdf_path, repo_root)

        try:
            preflight_pdf(pdf_path)
            inspect_pdf(pdf_path)
        except PdfInputError as exc:
            last_failure = {
                "result_status": exc.code.lower(),
                "reason": f"{provider}: {exc.code} - {exc}",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": rel_pdf,
                "pdf_sha256": pdf_sha,
                "downloaded_at": downloaded_at,
            }
            continue
        except ValueError as exc:
            last_failure = {
                "result_status": "pdf_text_unreadable",
                "reason": f"{provider}: {exc}",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": rel_pdf,
                "pdf_sha256": pdf_sha,
                "downloaded_at": downloaded_at,
            }
            continue

        try:
            docx_name = dataset_docx_filename(so_ky_hieu, doc_id)
        except ValueError as exc:
            return {
                "result_status": "invalid_document_number",
                "reason": f"Khong dat duoc ten DOCX tu so_ky_hieu {so_ky_hieu!r}: {exc}",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": rel_pdf,
                "pdf_sha256": pdf_sha,
                "docx_path": "",
                "docx_sha256": "",
                "resolved_document_number": "",
                "document_number_evidence": "",
                "downloaded_at": downloaded_at,
                "converter": "",
                "review_status": "NEEDS_MANUAL_REVIEW",
            }

        docx_dir.mkdir(parents=True, exist_ok=True)
        docx_target = docx_dir / docx_name
        provided_num = None if is_missing_document_number(so_ky_hieu) else so_ky_hieu
        try:
            out_docx, out_report = convert_pdf_to_docx(
                pdf_path,
                output_path=docx_target,
                document_number=provided_num,
                kind="base",
            )
            with zipfile.ZipFile(out_docx) as package:
                package.getinfo("word/document.xml")
            extracted_text, paragraph_count = _docx_text(out_docx)
            non_ws_chars = len(re.sub(r"\s+", "", extracted_text))
            if not extracted_text.strip() or paragraph_count <= 0:
                raise ValueError("DOCX sau chuyen doi khong co van ban doc duoc")
            report_data = json.loads(out_report.read_text(encoding="utf-8"))
            # Guard against multi-page scanned PDFs that only contain a short digital signature watermark.
            approx_pages = len(re.findall(rb"/Type\s*/Page\b", raw_pdf))
            if (approx_pages > 1 and non_ws_chars < 150) or non_ws_chars < 40:
                raise ValueError(
                    f"DOCX sau chuyen doi qua ngan ({non_ws_chars} ky tu), nghi ngo PDF scan chi co chu ky so"
                )
        except Exception as exc:
            docx_target.unlink(missing_ok=True)
            docx_target.with_suffix(".report.json").unlink(missing_ok=True)
            last_failure = {
                "result_status": "pdf_conversion_failed",
                "reason": f"{provider}: {type(exc).__name__}: {exc}",
                "source_provider": provider,
                "source_page_url": page_url,
                "source_file_url": final_file_url or pdf_url,
                "pdf_path": rel_pdf,
                "pdf_sha256": pdf_sha,
                "downloaded_at": downloaded_at,
            }
            continue

        resolved_num = str(report_data.get("document_number") or "")
        if not resolved_num and not is_missing_document_number(so_ky_hieu):
            resolved_num = normalize_document_number(so_ky_hieu)
        evidence_json = json.dumps(report_data.get("document_number_evidence") or [], ensure_ascii=False)
        docx_sha = _sha256_file(out_docx)

        return {
            "result_status": "converted",
            "reason": f"Da tai PDF co lop chu tu {provider} va chuyen sang DOCX ({paragraph_count} doan).",
            "source_provider": provider,
            "source_page_url": page_url,
            "source_file_url": final_file_url or pdf_url,
            "pdf_path": rel_pdf,
            "pdf_sha256": pdf_sha,
            "docx_path": _rel_posix(out_docx, repo_root),
            "docx_sha256": docx_sha,
            "resolved_document_number": resolved_num,
            "document_number_evidence": evidence_json,
            "downloaded_at": downloaded_at,
            "converter": CONVERTER_NAME,
            "review_status": "PENDING_REVIEW",
        }

    assert last_failure is not None
    return {
        "result_status": last_failure.get("result_status", "download_error"),
        "reason": last_failure.get("reason", "Khong tai hoac chuyen duoc PDF"),
        "source_provider": last_failure.get("source_provider", provider),
        "source_page_url": last_failure.get("source_page_url", page_url),
        "source_file_url": last_failure.get("source_file_url", ""),
        "pdf_path": last_failure.get("pdf_path", ""),
        "pdf_sha256": last_failure.get("pdf_sha256", ""),
        "docx_path": "",
        "docx_sha256": "",
        "resolved_document_number": "",
        "document_number_evidence": "",
        "downloaded_at": last_failure.get("downloaded_at", ""),
        "converter": "",
        "review_status": "NEEDS_MANUAL_REVIEW",
    }


def process_one_candidate(
    row: dict[str, str],
    *,
    output_dir: Path,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    dry_run: bool = False,
    opener: Callable[[urllib.request.Request, float], tuple[bytes, dict[str, str], str]] | None = None,
    limiter: RateLimiter | None = None,
    repo_root: Path = REPO_ROOT,
    enable_congbao: bool = True,
    vbpl_gateway_template: str = VBPL_GATEWAY_DOC_URL,
    vbpl_minio_template: str = VBPL_MINIO_DOWNLOAD_URL,
    vbpl_attachment_template: str = VBPL_ATTACHMENT_FALLBACK_URL,
    vbpl_page_template: str = VBPL_PAGE_URL,
    congbao_api_url: str = CONGBAO_SEARCH_API_URL,
    congbao_page_template: str = CONGBAO_SEARCH_PAGE_URL,
) -> tuple[dict[str, str], dict[str, str]]:
    """Process one source-error candidate and return (fallback_csv_row, batch_candidate_row)."""
    doc_id = str(row["id"])
    so_ky_hieu = (row.get("so_ky_hieu") or "").strip()
    orig_code = (row.get("failure_code") or "").strip()
    encoded_id = urllib.parse.quote(doc_id, safe="")
    planned_page = vbpl_page_template.format(doc_id=encoded_id)

    if dry_run:
        try:
            planned_docx = dataset_docx_filename(so_ky_hieu, doc_id)
            status = "would_fetch_official_pdf"
            reason = f"Du kien tra cuu VBPL/Cong bao va chuyen sang {planned_docx} (dry-run)."
        except ValueError as exc:
            status = "invalid_document_number"
            reason = f"Khong dat duoc ten DOCX tu so_ky_hieu {so_ky_hieu!r}: {exc}"
        fallback_row = {
            "id": doc_id,
            "so_ky_hieu": so_ky_hieu,
            "resolved_document_number": "",
            "original_failure_code": orig_code,
            "source_provider": "vbpl+congbao" if enable_congbao else "vbpl",
            "source_page_url": planned_page,
            "source_file_url": "",
            "pdf_path": "",
            "pdf_sha256": "",
            "docx_path": "",
            "docx_sha256": "",
            "downloaded_at": "",
            "converter": "",
            "result_status": status,
            "reason": reason,
            "review_status": "DRY_RUN",
        }
        cand_copy = dict(row)
        return fallback_row, cand_copy

    active_opener = opener or make_default_opener()
    active_limiter = limiter or RateLimiter()
    pdf_dir = output_dir / "pdf"
    docx_dir = output_dir / "docx"

    reasons: list[str] = []
    outcome: dict[str, str] | None = None

    # Step 1: VBPL lookup by ItemID
    vbpl_page, vbpl_pdfs, vbpl_err = discover_vbpl_pdf_urls(
        row,
        active_opener,
        active_limiter,
        gateway_url_template=vbpl_gateway_template,
        minio_url_template=vbpl_minio_template,
        attachment_url_template=vbpl_attachment_template,
        page_url_template=vbpl_page_template,
    )
    if vbpl_err and vbpl_err.startswith("identity_mismatch:"):
        outcome = {
            "result_status": "identity_mismatch",
            "reason": vbpl_err,
            "source_provider": "vbpl",
            "source_page_url": vbpl_page,
            "source_file_url": "",
            "pdf_path": "",
            "pdf_sha256": "",
            "docx_path": "",
            "docx_sha256": "",
            "resolved_document_number": "",
            "document_number_evidence": "",
            "downloaded_at": "",
            "converter": "",
            "review_status": "NEEDS_MANUAL_REVIEW",
        }
    elif vbpl_pdfs:
        outcome = _download_and_convert_pdf(
            provider="vbpl",
            page_url=vbpl_page,
            pdf_urls=vbpl_pdfs,
            row=row,
            pdf_dir=pdf_dir,
            docx_dir=docx_dir,
            corpus_dir=corpus_dir,
            opener=active_opener,
            limiter=active_limiter,
            repo_root=repo_root,
        )
        if outcome["result_status"] != "converted":
            reasons.append(outcome["reason"])
    elif vbpl_err:
        reasons.append(vbpl_err)

    # Step 2: Cong bao fallback if VBPL did not yield a converted DOCX
    if (
        enable_congbao
        and (outcome is None or outcome["result_status"] not in {"converted", "skipped_existing_corpus", "skipped_existing_output", "identity_mismatch"})
        and not is_missing_document_number(so_ky_hieu)
    ):
        cb_page, cb_pdfs, cb_err = discover_congbao_pdf_urls(
            row,
            active_opener,
            active_limiter,
            search_api_url=congbao_api_url,
            search_page_url_template=congbao_page_template,
        )
        if cb_pdfs:
            cb_outcome = _download_and_convert_pdf(
                provider="congbao",
                page_url=cb_page,
                pdf_urls=cb_pdfs,
                row=row,
                pdf_dir=pdf_dir,
                docx_dir=docx_dir,
                corpus_dir=corpus_dir,
                opener=active_opener,
                limiter=active_limiter,
                repo_root=repo_root,
            )
            if cb_outcome["result_status"] == "converted" or outcome is None:
                if reasons and cb_outcome["result_status"] != "converted":
                    cb_outcome["reason"] = "; ".join([*reasons, cb_outcome["reason"]])
                outcome = cb_outcome
            else:
                outcome["reason"] = f"{outcome['reason']}; {cb_outcome['reason']}"
        elif cb_err:
            reasons.append(cb_err)
            if outcome is not None:
                outcome["reason"] = "; ".join(dict.fromkeys([outcome["reason"], cb_err]))

    if outcome is None:
        outcome = {
            "result_status": "no_official_pdf",
            "reason": "; ".join(reasons) if reasons else "Khong tim thay PDF chinh thuc tren VBPL hoac Cong bao",
            "source_provider": "",
            "source_page_url": vbpl_page,
            "source_file_url": "",
            "pdf_path": "",
            "pdf_sha256": "",
            "docx_path": "",
            "docx_sha256": "",
            "resolved_document_number": "",
            "document_number_evidence": "",
            "downloaded_at": "",
            "converter": "",
            "review_status": "NEEDS_MANUAL_REVIEW",
        }

    fallback_row = {
        "id": doc_id,
        "so_ky_hieu": so_ky_hieu,
        "resolved_document_number": outcome["resolved_document_number"],
        "original_failure_code": orig_code,
        "source_provider": outcome["source_provider"],
        "source_page_url": outcome["source_page_url"],
        "source_file_url": outcome["source_file_url"],
        "pdf_path": outcome["pdf_path"],
        "pdf_sha256": outcome["pdf_sha256"],
        "docx_path": outcome["docx_path"],
        "docx_sha256": outcome["docx_sha256"],
        "downloaded_at": outcome["downloaded_at"],
        "converter": outcome["converter"],
        "result_status": outcome["result_status"],
        "reason": outcome["reason"],
        "review_status": outcome["review_status"],
    }

    cand_copy = dict(row)
    for transient in ("failure_code", "failure_detail", "download_priority"):
        cand_copy.pop(transient, None)
    if outcome["result_status"] == "converted":
        cand_copy.update(
            download_status="success",
            download_result=f"converted_official_pdf: {outcome['source_provider']} ({outcome['source_file_url']})",
            download_path=outcome["docx_path"],
            docx_sha256=outcome["docx_sha256"],
            resolved_document_number=outcome["resolved_document_number"],
            document_number_evidence=outcome["document_number_evidence"],
        )
    else:
        cand_copy.update(
            download_status="failed",
            download_result=f"{outcome['result_status']}: {outcome['reason']}",
            download_path="",
            docx_sha256="",
            resolved_document_number="",
            document_number_evidence="",
        )
    return fallback_row, cand_copy


def run_batch(
    *,
    output_dir: Path,
    catalog_db: Path | None = DEFAULT_CATALOG_DB,
    candidates_csv: Path = DEFAULT_CANDIDATES_CSV,
    failures_csv: Path = DEFAULT_FAILURES_CSV,
    relation_queue_csv: Path | None = DEFAULT_RELATION_QUEUE_CSV,
    corpus_dir: Path = DEFAULT_CORPUS_DIR,
    ids: list[str] | None = None,
    sort_mode: str = "recoverable",
    offset: int = 0,
    limit: int | None = None,
    min_interval: float = 0.6,
    dry_run: bool = False,
    enable_congbao: bool = True,
    opener: Callable[[urllib.request.Request, float], tuple[bytes, dict[str, str], str]] | None = None,
    limiter: RateLimiter | None = None,
    repo_root: Path = REPO_ROOT,
    fallback_csv_out: Path | None = None,
    vbpl_gateway_template: str = VBPL_GATEWAY_DOC_URL,
    vbpl_minio_template: str = VBPL_MINIO_DOWNLOAD_URL,
    vbpl_attachment_template: str = VBPL_ATTACHMENT_FALLBACK_URL,
    vbpl_page_template: str = VBPL_PAGE_URL,
    congbao_api_url: str = CONGBAO_SEARCH_API_URL,
    congbao_page_template: str = CONGBAO_SEARCH_PAGE_URL,
) -> dict:
    output_dir = Path(output_dir).resolve()
    corpus_dir = Path(corpus_dir).resolve()
    if output_dir == corpus_dir or corpus_dir in output_dir.parents:
        raise ValueError("Khong duoc xuat truc tiep vao kho chinh lightrag/.")

    eligible, all_candidates = load_source_error_pool(
        catalog_db=catalog_db,
        candidates_csv=candidates_csv,
        failures_csv=failures_csv,
    )
    selected = select_candidates(
        eligible,
        all_candidates=all_candidates,
        ids=ids,
        sort_mode=sort_mode,
        offset=offset,
        limit=limit,
        relation_queue_csv=relation_queue_csv,
    )

    active_limiter = limiter if limiter is not None else RateLimiter(min_interval=min_interval)
    active_opener = opener if (opener is not None or dry_run) else make_default_opener()

    fallback_rows: list[dict[str, str]] = []
    batch_candidates: list[dict[str, str]] = []
    status_counts: Counter[str] = Counter()
    provider_counts: Counter[str] = Counter()

    for row in selected:
        fb_row, cand_row = process_one_candidate(
            row,
            output_dir=output_dir,
            corpus_dir=corpus_dir,
            dry_run=dry_run,
            opener=active_opener,
            limiter=active_limiter,
            repo_root=repo_root,
            enable_congbao=enable_congbao,
            vbpl_gateway_template=vbpl_gateway_template,
            vbpl_minio_template=vbpl_minio_template,
            vbpl_attachment_template=vbpl_attachment_template,
            vbpl_page_template=vbpl_page_template,
            congbao_api_url=congbao_api_url,
            congbao_page_template=congbao_page_template,
        )
        fallback_rows.append(fb_row)
        batch_candidates.append(cand_row)
        status_counts[fb_row["result_status"]] += 1
        if fb_row["source_provider"]:
            provider_counts[fb_row["source_provider"]] += 1

    summary = {
        "dataset": DATASET,
        "dataset_revision": REVISION,
        "dry_run": dry_run,
        "eligible_source_error_pool": len(eligible),
        "selected_count": len(selected),
        "converted_count": status_counts.get("converted", 0),
        "status_counts": dict(sorted(status_counts.items())),
        "provider_counts": dict(sorted(provider_counts.items())),
        "min_interval_seconds": active_limiter.min_interval,
        "output_dir": _rel_posix(output_dir, repo_root),
    }

    if not dry_run or fallback_csv_out is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        csv_target = Path(fallback_csv_out).resolve() if fallback_csv_out is not None else (output_dir / "fallback_sources.csv")
        csv_target.parent.mkdir(parents=True, exist_ok=True)
        with csv_target.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FALLBACK_COLUMNS)
            writer.writeheader()
            writer.writerows(fallback_rows)
        summary["fallback_sources_csv"] = _rel_posix(csv_target, repo_root)

    if not dry_run:
        default_fb_csv = output_dir / "fallback_sources.csv"
        if fallback_csv_out is not None and Path(fallback_csv_out).resolve() != default_fb_csv.resolve():
            with default_fb_csv.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=FALLBACK_COLUMNS)
                writer.writeheader()
                writer.writerows(fallback_rows)

        cand_fields = list(dict.fromkeys(
            key for r in batch_candidates for key in r.keys()
        )) or ["id", "title", "so_ky_hieu"]
        for required_col in (
            "download_status",
            "download_result",
            "download_path",
            "resolved_document_number",
            "document_number_evidence",
            "docx_sha256",
        ):
            if required_col not in cand_fields:
                cand_fields.append(required_col)
        batch_cand_path = output_dir / "batch_candidates.csv"
        with batch_cand_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=cand_fields)
            writer.writeheader()
            writer.writerows(batch_candidates)
        summary["batch_candidates_csv"] = _rel_posix(batch_cand_path, repo_root)

        summary_path = output_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    summary["records"] = fallback_rows
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-db", type=Path, default=DEFAULT_CATALOG_DB,
                        help="Duong dan SQLite catalog tu DATA-A1 (mac dinh: runtime/catalog/catalog.sqlite).")
    parser.add_argument("--candidates", type=Path, default=DEFAULT_CANDIDATES_CSV,
                        help="CSV ung vien goc (chi doc, khong ghi de).")
    parser.add_argument("--failures", type=Path, default=DEFAULT_FAILURES_CSV,
                        help="CSV loi tai DOCX (dung khi chua co catalog SQLite).")
    parser.add_argument("--relation-queue", type=Path, default=DEFAULT_RELATION_QUEUE_CSV,
                        help="CSV hang doi quan he (tuy chon de uu tien van ban sua doi).")
    parser.add_argument("--id", nargs="+", dest="ids", default=None,
                        help="Chon mot hoac nhieu ID thuoc 335 ID loi nguon.")
    parser.add_argument("--sort", choices=("recoverable", "id"), default="recoverable",
                        help="Thu tu chon ID khi khong truyen --id.")
    parser.add_argument("--offset", type=int, default=0,
                        help="Bo qua N ung vien dau danh sach da sap xep.")
    parser.add_argument("--limit", type=int, default=None,
                        help="Gioi han so ID xu ly trong luot chay (so nguyen duong).")
    parser.add_argument("--min-interval", "--rate-limit", dest="min_interval", type=float, default=0.6,
                        help="Thoi gian nghi toi thieu (giay) giua hai yeu cau mang.")
    parser.add_argument("--output-dir", type=Path, default=REPO_ROOT / "runtime" / "fallback-batch-01",
                        help="Thu muc runtime luu PDF, DOCX va bao cao.")
    parser.add_argument("--fallback-csv", type=Path, default=None,
                        help="Duong dan xuat them fallback_sources.csv (tuy chon).")
    parser.add_argument("--no-congbao", action="store_true",
                        help="Tat tra cuu du phong tren Cong bao.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Lap ke hoach ngoai tuyen, khong goi mang va khong ghi tep DOCX/PDF.")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    try:
        result = run_batch(
            output_dir=args.output_dir,
            catalog_db=args.catalog_db,
            candidates_csv=args.candidates,
            failures_csv=args.failures,
            relation_queue_csv=args.relation_queue,
            ids=args.ids,
            sort_mode=args.sort,
            offset=args.offset,
            limit=args.limit,
            min_interval=args.min_interval,
            dry_run=args.dry_run,
            enable_congbao=not args.no_congbao,
            fallback_csv_out=args.fallback_csv,
        )
    except ValueError as exc:
        parser.exit(2, f"Loi tham so: {exc}\n")
    except FileNotFoundError as exc:
        parser.exit(2, f"Thieu du lieu dau vao: {exc}\n")

    records = result.pop("records", [])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    for item in records[:20]:
        print(f"{item['id']}\t{item['so_ky_hieu']}\t{item['result_status']}\t{item['source_provider']}\t{item['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
