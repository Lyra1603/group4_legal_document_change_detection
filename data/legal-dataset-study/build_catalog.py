"""Dung catalog SQLite chi-doc-tu-CSV (documents, files, audits, cases), giu ID dang TEXT."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
DEFAULT_DATA_DIR = SCRIPT_DIR / "data"
DEFAULT_CORPUS_DIR = DEFAULT_DATA_DIR / "lightrag"
DEFAULT_MANIFEST = REPO_ROOT / "data" / "manifest.csv"
DEFAULT_OUTPUT = REPO_ROOT / "runtime" / "catalog" / "catalog.sqlite"
DATASET_PREFIXES = ("th1nhng0:", "th1nhng0/vietnamese-legal-documents:")
_CHUNK_SIZE = 1024 * 1024

SCHEMA_SQL = """
CREATE TABLE documents (
    id TEXT PRIMARY KEY,
    title TEXT,
    so_ky_hieu TEXT,
    resolved_document_number TEXT,
    document_number_evidence TEXT,
    ngay_ban_hanh TEXT,
    loai_van_ban TEXT,
    ngay_co_hieu_luc TEXT,
    ngay_het_hieu_luc TEXT,
    nguon_thu_thap TEXT,
    ngay_dang_cong_bao TEXT,
    nganh TEXT,
    linh_vuc TEXT,
    co_quan_ban_hanh TEXT,
    chuc_danh TEXT,
    nguoi_ky TEXT,
    pham_vi TEXT,
    thong_tin_ap_dung TEXT,
    tinh_trang_hieu_luc TEXT,
    download_status TEXT,
    download_result TEXT,
    download_result_code TEXT,
    download_path TEXT,
    docx_sha256 TEXT,
    source_html_sha256 TEXT,
    failure_stage TEXT,
    failure_code TEXT,
    failure_detail TEXT,
    dataset_revision TEXT,
    last_attempt_at TEXT,
    selection_round TEXT,
    proposed_group TEXT,
    download_priority TEXT,
    review_status TEXT,
    rule_ids TEXT
);

CREATE TABLE files (
    path TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    document_id TEXT,
    file_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    link_status TEXT NOT NULL,
    in_migration INTEGER NOT NULL DEFAULT 0,
    old_path TEXT
);

CREATE TABLE audits (
    audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
    audit_type TEXT NOT NULL,
    document_id TEXT NOT NULL,
    status TEXT,
    flags TEXT,
    source_sha256 TEXT,
    docx_sha256 TEXT,
    checked_at TEXT,
    dataset_revision TEXT,
    source_file TEXT NOT NULL,
    details_json TEXT NOT NULL
);

CREATE TABLE cases (
    case_key INTEGER PRIMARY KEY AUTOINCREMENT,
    pair_id TEXT NOT NULL,
    lineage_id TEXT,
    document_id TEXT NOT NULL,
    dataset_id TEXT,
    role TEXT,
    format TEXT,
    local_path TEXT,
    sha256 TEXT,
    document_number TEXT,
    document_title TEXT,
    issuing_body TEXT,
    document_date TEXT,
    review_status TEXT,
    annotator TEXT,
    reviewer TEXT,
    source_page_url TEXT,
    source_file_url TEXT,
    parent_files TEXT,
    details_json TEXT NOT NULL
);

CREATE INDEX idx_documents_download_status ON documents(download_status);
CREATE INDEX idx_documents_failure_code ON documents(failure_code);
CREATE INDEX idx_documents_so_ky_hieu ON documents(so_ky_hieu);
CREATE INDEX idx_files_document_id ON files(document_id);
CREATE INDEX idx_audits_doc_type ON audits(document_id, audit_type);
CREATE INDEX idx_audits_type_status ON audits(audit_type, status);
CREATE INDEX idx_cases_pair_id ON cases(pair_id);
CREATE INDEX idx_cases_dataset_id ON cases(dataset_id);
"""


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


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _rel_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(os.path.relpath(path.resolve(), root.resolve())).as_posix()


def _norm_path_key(raw: str) -> str:
    return raw.replace("\\", "/").strip().casefold()


def _extract_dataset_id(manifest_doc_id: str) -> str:
    text = (manifest_doc_id or "").strip()
    for prefix in DATASET_PREFIXES:
        if text.startswith(prefix):
            return text[len(prefix):]
    return ""


def _infer_id_from_filename(filename: str, known_ids: set[str]) -> str | None:
    stem = Path(filename).stem
    for candidate_id in sorted(known_ids, key=len, reverse=True):
        if stem.endswith("-" + candidate_id) or stem == f"vbpl-{candidate_id}":
            return candidate_id
    return None


def build_catalog(
    *,
    root: Path = REPO_ROOT,
    data_dir: Path | None = None,
    corpus_dir: Path | None = None,
    manifest_path: Path | None = None,
    output_path: Path = DEFAULT_OUTPUT,
) -> dict:
    root = Path(root).resolve()
    data_dir = Path(data_dir).resolve() if data_dir is not None else (root / "data/legal-dataset-study/data")
    corpus_dir = Path(corpus_dir).resolve() if corpus_dir is not None else (data_dir / "lightrag")
    manifest_path = Path(manifest_path).resolve() if manifest_path is not None else (root / "data/manifest.csv")
    output_path = Path(output_path).resolve()

    candidates_path = data_dir / "ung_vien_dan_su.csv"
    if not candidates_path.is_file():
        raise FileNotFoundError(f"Khong tim thay CSV ung vien: {candidates_path}")

    candidates = _read_csv_rows(candidates_path)
    failures_path = data_dir / "docx_failures.csv"
    failures = _read_csv_rows(failures_path)
    failures_by_id = {r["id"]: r for r in failures if r.get("id")}

    evidence_path = data_dir / "ung_vien_dan_su_luot2_evidence.csv"
    evidence_by_id = {r["id"]: r for r in _read_csv_rows(evidence_path) if r.get("id")}

    migration_path = data_dir / "docx_filename_migration.csv"
    migration_by_new_path = {}
    for row in _read_csv_rows(migration_path):
        if row.get("new_path"):
            migration_by_new_path[_norm_path_key(row["new_path"])] = row

    doc_rows = []
    known_ids: set[str] = set()
    by_download_path: dict[str, dict[str, str]] = {}
    for row in candidates:
        doc_id = str(row["id"])
        if doc_id in known_ids:
            raise ValueError(f"ID bi trung trong {candidates_path}: {doc_id!r}")
        known_ids.add(doc_id)
        dl_path = row.get("download_path", "")
        if dl_path:
            by_download_path[_norm_path_key(dl_path)] = row
        dl_result = row.get("download_result", "")
        result_code = dl_result.partition(":")[0].strip() if dl_result else ""
        fail = failures_by_id.get(doc_id, {})
        ev = evidence_by_id.get(doc_id, {})
        html_hash = row.get("source_html_sha256", "") or fail.get("source_html_sha256", "")
        doc_rows.append((
            doc_id,
            row.get("title", ""),
            row.get("so_ky_hieu", ""),
            row.get("resolved_document_number", ""),
            row.get("document_number_evidence", ""),
            row.get("ngay_ban_hanh", ""),
            row.get("loai_van_ban", ""),
            row.get("ngay_co_hieu_luc", ""),
            row.get("ngay_het_hieu_luc", ""),
            row.get("nguon_thu_thap", ""),
            row.get("ngay_dang_cong_bao", ""),
            row.get("nganh", ""),
            row.get("linh_vuc", ""),
            row.get("co_quan_ban_hanh", ""),
            row.get("chuc_danh", ""),
            row.get("nguoi_ky", ""),
            row.get("pham_vi", ""),
            row.get("thong_tin_ap_dung", ""),
            row.get("tinh_trang_hieu_luc", ""),
            row.get("download_status", ""),
            dl_result,
            result_code,
            dl_path,
            row.get("docx_sha256", ""),
            html_hash,
            fail.get("failure_stage", ""),
            fail.get("failure_code", ""),
            fail.get("failure_detail", ""),
            fail.get("dataset_revision", ""),
            fail.get("last_attempt_at", ""),
            ev.get("selection_round", ""),
            ev.get("proposed_group", ""),
            ev.get("download_priority", ""),
            ev.get("review_status", ""),
            ev.get("rule_ids", ""),
        ))

    file_rows = []
    link_counter: Counter[str] = Counter()
    docx_paths = sorted(
        corpus_dir.glob("*.docx") if corpus_dir.is_dir() else [],
        key=lambda p: _rel_posix(p, root),
    )
    for path in docx_paths:
        rel_path = _rel_posix(path, root)
        norm_key = _norm_path_key(rel_path)
        mapped = by_download_path.get(norm_key)
        mig = migration_by_new_path.get(norm_key)
        doc_id = None
        link_status = "unmapped"
        if mapped is not None:
            doc_id = str(mapped["id"])
            dl_status = mapped.get("download_status", "")
            dl_code = mapped.get("download_result", "").partition(":")[0].strip()
            if dl_status == "success":
                link_status = "mapped_success"
            elif dl_code == "skipped_unverified":
                link_status = "mapped_unverified"
            else:
                link_status = "mapped_other"
        elif mig is not None and mig.get("id"):
            doc_id = str(mig["id"])
            link_status = "mapped_migration"
        else:
            inferred = _infer_id_from_filename(path.name, known_ids)
            if inferred is not None:
                doc_id = inferred
                link_status = "mapped_filename_suffix"
        link_counter[link_status] += 1
        file_rows.append((
            rel_path,
            path.name,
            doc_id,
            "DOCX",
            int(path.stat().st_size),
            _sha256_file(path),
            link_status,
            1 if mig is not None else 0,
            mig.get("old_path", "") if mig is not None else "",
        ))

    audit_specs = [
        ("corpus_quality", data_dir / "corpus_quality_audit.csv", "quality_status", "flags", "source_sha256", "docx_sha256", "", "dataset_revision"),
        ("document_number", data_dir / "document_number_audit.csv", "check_status", "", "html_sha256", "", "checked_at", ""),
        ("conversion_review_group", data_dir / "conversion_review_groups.csv", "verified_conversion", "group", "", "", "", ""),
        ("number_rules_retest", data_dir / "number_rules_retest.csv", "test_result", "previous_error", "", "", "tested_at", "dataset_revision"),
        ("short_source_review", data_dir / "short_source_review.csv", "conclusion", "content_analysis_eligibility", "source_sha256", "", "checked_at", "dataset_revision"),
        ("docx_failure", failures_path, "failure_code", "failure_stage", "source_html_sha256", "", "last_attempt_at", "dataset_revision"),
    ]
    audit_rows = []
    audits_by_type: Counter[str] = Counter()
    for audit_type, csv_path, status_col, flags_col, src_hash_col, docx_hash_col, checked_col, rev_col in audit_specs:
        if not csv_path.is_file():
            continue
        rel_src = _rel_posix(csv_path, root)
        for row in _read_csv_rows(csv_path):
            doc_id = str(row.get("id", ""))
            if not doc_id:
                continue
            audit_rows.append((
                audit_type,
                doc_id,
                row.get(status_col, "") if status_col else "",
                row.get(flags_col, "") if flags_col else "",
                row.get(src_hash_col, "") if src_hash_col else "",
                row.get(docx_hash_col, "") if docx_hash_col else "",
                row.get(checked_col, "") if checked_col else "",
                row.get(rev_col, "") if rev_col else "",
                rel_src,
                json.dumps(row, ensure_ascii=False),
            ))
            audits_by_type[audit_type] += 1

    case_rows = []
    for row in _read_csv_rows(manifest_path):
        doc_id = str(row.get("document_id", ""))
        case_rows.append((
            row.get("pair_id", ""),
            row.get("lineage_id", ""),
            doc_id,
            _extract_dataset_id(doc_id),
            row.get("role", ""),
            row.get("format", ""),
            row.get("local_path", ""),
            row.get("sha256", ""),
            row.get("document_number", ""),
            row.get("document_title", ""),
            row.get("issuing_body", ""),
            row.get("document_date", ""),
            row.get("review_status", ""),
            row.get("annotator", ""),
            row.get("reviewer", ""),
            row.get("source_page_url", ""),
            row.get("source_file_url", ""),
            row.get("parent_files", ""),
            json.dumps(row, ensure_ascii=False),
        ))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_db = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=output_path.parent, prefix=".catalog_", suffix=".sqlite.tmp", delete=False
        ) as handle:
            tmp_db = Path(handle.name)
        conn = sqlite3.connect(str(tmp_db))
        try:
            conn.executescript(SCHEMA_SQL)
            conn.executemany(
                f"INSERT INTO documents VALUES ({','.join('?' * 35)})",
                doc_rows,
            )
            conn.executemany(
                "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                file_rows,
            )
            conn.executemany(
                """INSERT INTO audits (
                    audit_type, document_id, status, flags, source_sha256,
                    docx_sha256, checked_at, dataset_revision, source_file, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                audit_rows,
            )
            conn.executemany(
                """INSERT INTO cases (
                    pair_id, lineage_id, document_id, dataset_id, role, format,
                    local_path, sha256, document_number, document_title, issuing_body,
                    document_date, review_status, annotator, reviewer,
                    source_page_url, source_file_url, parent_files, details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                case_rows,
            )
            conn.commit()
            source_err_counts = dict(conn.execute(
                """SELECT failure_code, COUNT(*) FROM documents
                   WHERE failure_code IN ('empty_or_invalid_html', 'not_found')
                   GROUP BY failure_code ORDER BY failure_code"""
            ).fetchall())
        finally:
            conn.close()
        os.replace(tmp_db, output_path)
        tmp_db = None
    finally:
        if tmp_db is not None:
            tmp_db.unlink(missing_ok=True)

    return {
        "db_path": str(output_path),
        "documents": len(doc_rows),
        "files": len(file_rows),
        "files_by_link_status": dict(sorted(link_counter.items())),
        "audits": len(audit_rows),
        "audits_by_type": dict(sorted(audits_by_type.items())),
        "cases": len(case_rows),
        "source_error_ids": {
            **source_err_counts,
            "total": sum(source_err_counts.values()),
        },
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--corpus-dir", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    summary = build_catalog(
        root=args.root,
        data_dir=args.data_dir,
        corpus_dir=args.corpus_dir,
        manifest_path=args.manifest,
        output_path=args.output,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
