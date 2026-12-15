"""Join civil corpus inventory and existing audits without changing source files."""
import argparse
import csv
import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from audit_corpus_quality import read_csv

DATA = Path(__file__).resolve().parent / "data"


def index(rows):
    result = defaultdict(list)
    for row in rows:
        result[row["id"]].append(row)
    return result


def digest(path):
    if os.name == "nt":
        absolute = os.path.abspath(path)
        sep = chr(92)
        prefix = sep * 2 + "?" + sep
        if not absolute.startswith(prefix):
            absolute = (prefix + "UNC" + sep + absolute[2:]
                        if absolute.startswith(sep * 2) else prefix + absolute)
        path = Path(absolute)
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def build(data, docx_dir):
    candidates = index(read_csv(data / "ung_vien_dan_su.csv"))
    quality = index(read_csv(data / "corpus_quality_audit.csv"))
    numbers = index(read_csv(data / "document_number_audit.csv"))
    files = defaultdict(list)
    for path in sorted(docx_dir.glob("*.docx")):
        # Match the full ID suffix, including UUIDs with hyphens.
        positions = (i for i, char in enumerate(path.stem) if char == "-")
        identity = next((path.stem[i + 1:] for i in positions
                         if path.stem[i + 1:] in candidates), "")
        files[identity].append(path)

    for identity, rows in sorted(candidates.items()):
        row = rows[0]
        paths = files.get(identity, [])
        audits = quality.get(identity, [])
        flags = []
        if len(rows) > 1:
            flags.append("DUPLICATE_CANDIDATE_ID")
        if not paths:
            flags.append("DOCX_MISSING")
        if len(paths) > 1:
            flags.append("MULTIPLE_DOCX_FOR_ID")
        if row["download_status"] != "success":
            flags.append("DOWNLOAD_NOT_SUCCESS")
        for path in paths or [None]:
            issues = flags.copy()
            current_hash = ""
            audit = {}
            if path:
                try:
                    current_hash = digest(path)
                except OSError:
                    issues.append("DOCX_READ_ERROR")
                expected = row.get("docx_sha256", "")
                if not expected:
                    issues.append("DOWNLOAD_HASH_NOT_RECORDED")
                elif current_hash and current_hash != expected:
                    issues.append("DOWNLOAD_HASH_MISMATCH")
                matching = [item for item in audits if current_hash and
                            item.get("docx_sha256") == current_hash]
                if len(matching) == 1:
                    audit = matching[0]
                    if audit["quality_status"] != "PASS_SAMPLED":
                        issues.append("CONTENT_REVIEW")
                    if audit["source_status"] != "SOURCE_READABLE":
                        issues.append("SOURCE_NOT_VERIFIED")
                elif current_hash:
                    issues.append("QUALITY_AUDIT_MISSING" if not audits else
                                  "QUALITY_AUDIT_AMBIGUOUS" if matching else "QUALITY_AUDIT_STALE")
            if numbers.get(identity):
                issues.append("NUMBER_AUDIT_EXISTS")
            yield dict(id=identity, number=row.get("resolved_document_number") or row["so_ky_hieu"],
                       filename=path.name if path else "", sha256=current_hash,
                       download_status=row["download_status"],
                       quality_status=audit.get("quality_status", ""),
                       quality_flags=audit.get("flags", ""),
                       number_audit_status="|".join(sorted({item["check_status"]
                                                           for item in numbers.get(identity, [])})),
                       flags="|".join(issues))
    for path in files.get("", []):
        yield dict(id="", number="", filename=path.name, sha256="", download_status="",
                   quality_status="", quality_flags="", number_audit_status="",
                   flags="DOCX_WITHOUT_CANDIDATE_ID")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=DATA)
    parser.add_argument("--docx-dir", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    corpus = args.docx_dir or args.data_dir / "lightrag"
    if not corpus.is_dir():
        parser.error(f"DOCX directory does not exist: {corpus}")
    rows = list(build(args.data_dir, corpus))
    if not rows:
        parser.error("No candidate or DOCX rows")
    args.output_dir.mkdir(parents=True, exist_ok=True)
    with (args.output_dir / "readiness.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = dict(rows=len(rows), candidate_ids=len({row["id"] for row in rows if row["id"]}),
                   docx_rows=sum(bool(row["filename"]) for row in rows),
                   flags=dict(Counter(flag for row in rows for flag in row["flags"].split("|") if flag)))
    output = json.dumps(summary, ensure_ascii=False, indent=2)
    (args.output_dir / "summary.json").write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
