"""Prepare a reviewable DOCX batch without modifying the live corpus."""
from pathlib import Path
import sys
import argparse
import csv
import json
from zipfile import BadZipFile, ZipFile

from lxml import etree


if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import docx_text, parse_dataset_id, read_csv, sha256_bytes, sha256_file
from backend.app.corpus.naming import matching_docx

ROOT = Path(__file__).resolve().parents[2]
from backend.app.document_processing.document_number import normalize_document_number

CATALOG = Path("data/legal-dataset-study/data/ung_vien_dan_su.csv")
CORPUS = CATALOG.parent / "lightrag"
REVISION = "8977887f17be2defae4c5171d55562e1cde7d695"


def unique_by_id(rows):
    result = {}
    for row in rows:
        identity = row["id"].strip()
        if not identity or identity in result:
            raise ValueError(f"Missing or duplicate ID: {identity!r}")
        result[identity] = row
    return result


def same_number(left, right):
    if left == right:
        return True
    try:
        return normalize_document_number(left) == normalize_document_number(right)
    except ValueError:
        return False


def catalog_conflict(current, installed_path, number, digest):
    if current is None:
        return "CATALOG_RECORD_MISSING"
    if current.get("download_status") != "success":
        return "CATALOG_DOWNLOAD_NOT_SUCCESSFUL"
    resolved = current.get("resolved_document_number")
    if not same_number(current.get("so_ky_hieu"), number) or (resolved and not same_number(resolved, number)):
        return "CATALOG_NUMBER_MISMATCH"
    if (current.get("download_path") or "").replace("\\", "/") != installed_path.as_posix():
        return "CATALOG_PATH_MISMATCH"
    # Older successful downloads may lack a hash. The caller compares the actual bytes.
    if current.get("docx_sha256") and current["docx_sha256"] != digest:
        return "CATALOG_HASH_MISMATCH"
    return None


def build(stage, root, source):
    catalog = unique_by_id(read_csv(root / CATALOG))
    metadata = unique_by_id(read_csv(root / CATALOG.with_name("metadata.csv")))
    files = sorted(stage.glob("*.docx"))
    for identity, row in unique_by_id(read_csv(source)).items():
        current = catalog.get(identity)
        known = metadata.get(identity)
        number = row.get("so_ky_hieu", "")
        matches = [path for path in files if parse_dataset_id(path.name, (identity,)) == identity]
        record = dict(id=identity, number=number, status="REVIEW", detail="")
        if not known or not number or number != known["so_ky_hieu"]:
            record.update(detail="ID_OR_METADATA_NUMBER_MISMATCH")
        elif not matches:
            record.update(status="NEEDS_SOURCE", detail=row.get("download_result", ""))
        elif len(matches) != 1:
            record.update(detail="MULTIPLE_STAGED_FILES")
        else:
            path, = matches
            try:
                payload = path.read_bytes()
                digest = sha256_bytes(payload)
                with ZipFile(path) as package:
                    package.getinfo("word/document.xml")
                body, _ = docx_text(path)
            except (OSError, ValueError, KeyError, BadZipFile, etree.XMLSyntaxError):
                record.update(detail="UNREADABLE_DOCX")
                yield record, None, None
                continue
            record.update(filename=path.name, sha256=digest)
            if (not body or row.get("download_status") != "success"
                    or row.get("docx_sha256") != digest
                    or not same_number(row.get("resolved_document_number"), number)
                    or not row.get("document_number_evidence")):
                record.update(detail="TEXT_HASH_OR_IDENTITY_NOT_VERIFIED")
            else:
                installed = matching_docx(root / CORPUS, identity)
                if len(installed) == 1 and sha256_file(installed[0]) == digest:
                    conflict = catalog_conflict(current, installed[0].relative_to(root), number, digest)
                    if conflict:
                        record.update(detail=conflict)
                    else:
                        record.update(status="ALREADY_PRESENT")
                elif installed or (current and current.get("download_status") == "success"):
                    record.update(detail="EXISTING_CORPUS_RECORD_CONFLICT")
                else:
                    record.update(status="READY_FOR_SOURCE_REVIEW", new_catalog_id=current is None,
                                  source_revision=REVISION, historical_version_verified=False)
                    patch = {**(current or known), "download_status": "success",
                             "download_result": "Staged DOCX, pending source review",
                             "download_path": (CORPUS / path.name).as_posix(),
                             "docx_sha256": digest, "resolved_document_number": row["resolved_document_number"],
                             "document_number_evidence": row["document_number_evidence"]}
                    yield record, patch, payload
                    continue
        yield record, None, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", required=True, type=Path)
    parser.add_argument("--candidates", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    results = list(build(args.stage, ROOT, args.candidates))
    if not results:
        parser.error("No candidate rows")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    records, patches = [], []
    for record, patch, payload in results:
        records.append(record)
        if patch:
            path = args.output_dir / patch["download_path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
            patches.append(patch)
    (args.output_dir / "review.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = list(dict.fromkeys(key for row in patches for key in row)) or ["id"]
    with (args.output_dir / "catalog-patch.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(patches)
    for record in records:
        print(record["id"], record["status"], record["detail"])


if __name__ == "__main__":
    main()
