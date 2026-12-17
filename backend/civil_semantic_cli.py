"""Batch extract civil-law attributes from DOCX and export semantic relations."""

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from unicodedata import normalize
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .app.context.civil_semantic_graph import extract_attributes, extract_block, relate, verify_change
from .app.context.corpus_snapshot import capture_binding, require_binding
from .app.context.document_graph import CORPUS_DIR
from .app.context.numbered_provisions import extract_numbered_attributes
from .app.context.attached_provisions import extract_attached_attributes
from .app.document_processing.document_number import normalize_document_number
from .app.document_processing.parser.legal_structure_parser import parse_docx

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/legal-dataset-study/data"
DEFAULT_FIXTURE = ROOT / Path("data/semantic-relation-cases/sources.json")


def filesystem_path(path):
    """Use extended Windows paths for IO and consistent catalog identity."""
    path = Path(path).resolve()
    value = str(path)
    if os.name == "nt" and not value.startswith("\\\\?\\"):
        value = "\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\") else "\\\\?\\" + value
    return Path(value)


def review_candidates(tree):
    """Keep excluded source wording for review without treating it as an active rule."""
    result = []
    blocks = {b["source_ref"]: b for b in tree["source_blocks"]}
    for segment in tree.get("outside", []):
        block = blocks[segment["source_ref"]]
        text = block["text"][segment["start"]:segment["end"]]
        values = {k:v for k,v in extract_block(text, segment["start"]).items() if v["status"] == "FOUND"}
        if values:
            result.append(dict(source_ref=segment["source_ref"], start=segment["start"], end=segment["end"], quote=text, region=segment["region"], block_kind=block["kind"], values=values, status="NEEDS_REVIEW", reason="OUTSIDE_PARSED_BODY"))
    return result


def write_json(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def normalized_number(value):
    try:
        return normalize_document_number(value) if value else None
    except ValueError:
        return None


def read_catalog(path, corpus):
    if path is None:
        return {}, set()
    matches = defaultdict(list)
    numbers = defaultdict(set)
    ids = Counter()
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            number = normalized_number(row.get("so_ky_hieu"))
            if number and row.get("id"):
                numbers[number].add(row["id"])
            if row.get("download_status") == "success" and row.get("download_path"):
                relative = Path(row["download_path"])
                candidates = [filesystem_path(ROOT / relative), filesystem_path(corpus / relative)]
                if relative.is_relative_to(CORPUS_DIR):
                    candidates.append(filesystem_path(corpus / relative.relative_to(CORPUS_DIR)))
                files = {p for p in candidates if p.is_relative_to(corpus) and p.is_file()}
                if len(files) != 1:
                    continue
                matches[files.pop()].append(row)
                ids[row.get("id")] += 1
    ambiguous = {key for key, values in numbers.items() if len(values) > 1}
    for records in matches.values():
        if any(ids[row.get("id")] > 1 for row in records):
            ambiguous.update(normalized_number(row.get("so_ky_hieu")) for row in records)
    return matches, ambiguous


def scan(path, display_path, metadata):
    row = metadata[0] if len(metadata) == 1 and metadata[0].get("id") else {}
    doc_id = f"dataset:{row['id']}" if row else f"file:{display_path}"
    node = {
        "document_id": doc_id, "number": normalized_number(row.get("so_ky_hieu")),
        "title": row.get("title") or path.stem,
        "source_url": row.get("source_url"), "path": display_path,
        "metadata_status": ("MATCHED" if row else "AMBIGUOUS" if metadata else "MISSING"),
        "source_kind": "CORPUS_DOCX", "version_sha256": None,
        "catalog_effective_from": row.get("ngay_co_hieu_luc") or None,
        "catalog_effective_to": row.get("ngay_het_hieu_luc") or None,
        "legal_version_verified": False,
    }
    try:
        digest = sha256(path.read_bytes()).hexdigest()
        node["version_sha256"] = digest
        tree = parse_docx(path, doc_id)
        attrs = list(extract_attributes(tree, doc_id, node["number"]))
        fallback = list(extract_numbered_attributes(tree, doc_id))
        attrs.extend(fallback)
        attached, components = extract_attached_attributes(tree, doc_id, node["number"])
        attrs.extend(attached)
        node["attachment_components"] = components
        node["attached_attribute_records"] = len(attached)
        node["attribute_scopes"] = sorted({r.get("extraction_scope", "ARTICLES") for r in attrs})
        covered = {(r["source_ref"], r["start"], r["end"]) for r in fallback + attached}
        candidates = [r for r in review_candidates(tree) if (r["source_ref"], r["start"], r["end"]) not in covered]
        node["review_candidates"] = candidates
        node["review_candidate_count"] = len(candidates)
        node["attribute_structure"] = "SOURCE_BODY" if fallback else "ARTICLES" if tree["articles"] else "UNSUPPORTED"
        has_attribute = any(value["status"] == "FOUND" for attr in attrs for value in attr["values"].values())
        node.update(
            status="EXTRACTED" if has_attribute else "NO_GROUNDED_ATTRIBUTES",
            attributes_count=len(attrs), parser_status=tree["status"],
            parser_warnings=sorted({warning["code"] for warning in tree["warnings"]}),
        )
        if not has_attribute:
            node["reason"] = "NO_PARSED_ARTICLES" if not tree["articles"] else "NO_ATTRIBUTE_PATTERN_MATCH"
    except (OSError, ValueError, KeyError, ParseError, BadZipFile, RecursionError) as exc:
        node.update(status="READ_ERROR", attributes_count=0, reason=type(exc).__name__, error=str(exc))
        attrs = []
    return node, attrs


def validate_cases(decisions, fixture, corpus):
    """Check the recorded cases using the source documents of this corpus run."""
    change = fixture["change"]

    def decision(number, article, clause):
        matches = [
            item for item in decisions
            if item["source"]["number"] == change["target_number"]
            and (item["target"]["number"], item["target"]["article"], item["target"]["clause"])
            == (number, article, clause)
        ]
        if len(matches) != 1:
            raise ValueError(f"Cần đúng một quyết định cho {number}, khoản {clause} Điều {article}; có {len(matches)}.")
        return matches[0]

    def contains_reference(endpoint, number):
        tree = parse_docx(corpus / endpoint["path"])
        return any(number in block["text"] for block in tree["source_blocks"])

    positive = decision("21/2021/NĐ-CP", "23", "2")
    negative = decision("21/2021/NĐ-CP", "23", "5")
    mortgage = decision("91/2015/QH13", "319", "2")
    no_direct_reference = not (
        contains_reference(positive["source"], "21/2021") or contains_reference(positive["target"], "99/2022")
    )
    for record in (positive, negative, mortgage):
        for endpoint in (record["source"], record["target"], *record["context_evidence"]):
            path = corpus / endpoint["path"]
            if sha256(path.read_bytes()).hexdigest() != endpoint["version_sha256"]:
                raise ValueError("CASE_SNAPSHOT_CHANGED")
            tree = parse_docx(path, endpoint["document_id"])
            block = next(b for b in tree["source_blocks"] if b["source_ref"] == endpoint["source_ref"])
            if block["text"][endpoint["start"]:endpoint["end"]] != endpoint["quote"]:
                raise ValueError("CASE_SOURCE_QUOTE_MISMATCH")
    if change["target_version_sha256"] != positive["source"]["version_sha256"]:
        raise ValueError("CHANGE_FIXTURE_SNAPSHOT_MISMATCH")
    change = {**change, "target_id": positive["source_id"]}
    impact = verify_change(positive, change)
    return [
        {"case": "RG-04", "passed": positive["status"] == "SUPPORTED" and no_direct_reference,
         "edge": positive, "no_direct_reference_checked": no_direct_reference,
         "reference_check_scope": "Số hiệu đối ứng trong tất cả khối văn bản parser đọc từ hai DOCX"},
        {"case": "RG-05", "passed": negative["status"] == "REJECTED", "decision": negative},
        {"case": "RG-06", "passed": impact["status"] == "NO_IMPACT_SHOWN",
         "edge": positive, "impact": impact},
        {"case": "BLDS-319", "passed": mortgage["status"] == "SUPPORTED", "edge": mortgage},
    ]


def run(corpus, catalog_path, output, case_sources=None):
    corpus = filesystem_path(corpus)
    if not corpus.is_dir():
        raise ValueError(f"Không tìm thấy thư mục DOCX: {corpus}")
    paths = sorted(
        (p for p in corpus.rglob("*") if p.is_file() and p.suffix.lower() == ".docx"),
        key=lambda p: normalize("NFC", p.relative_to(corpus).as_posix()),
    )
    if not paths:
        raise ValueError(f"Không tìm thấy tệp DOCX: {corpus}")
    corpus_binding = capture_binding(corpus, catalog_path) if catalog_path and not case_sources else None
    catalog, ambiguous_numbers = read_catalog(catalog_path, corpus)
    fixture = json.loads(case_sources.read_text(encoding="utf-8")) if case_sources else None
    expected = {}
    if fixture:
        for entry in fixture["documents"]:
            path = (corpus / entry["path"]).resolve()
            rows = catalog.get(path, [])
            if (len(rows) != 1 or rows[0]["id"] != entry["id"]
                    or normalized_number(rows[0]["so_ky_hieu"]) != entry["number"]
                    or sha256(path.read_bytes()).hexdigest() != entry["sha256"]):
                raise ValueError(f"CASE_SOURCE_ID_OR_SNAPSHOT_MISMATCH: {entry['path']}")
            expected[path] = entry
        paths = sorted(expected)
    output.mkdir(parents=True, exist_ok=False)
    statuses, field_counts = Counter(), Counter()
    review_records = []
    nodes, role_docs = [], []
    snapshot = sha256()
    attribute_index = {}

    with (output / "attributes.jsonl").open("wb") as stream:
        for path in paths:
            relative = normalize("NFC", path.relative_to(corpus).as_posix())
            node, attrs = scan(path, relative, catalog.get(path.resolve(), []))
            if node["number"] in ambiguous_numbers:
                node["identity_review"] = "AMBIGUOUS_CATALOG_IDENTITY"
            review_records.extend(dict(document_id=node["document_id"], path=relative, version_sha256=node["version_sha256"], **candidate) for candidate in node.pop("review_candidates", []))
            nodes.append(node)
            snapshot.update(json.dumps([relative, node["version_sha256"]]).encode())
            statuses[node["status"]] += 1
            attribute_index[node["document_id"]] = {"offset": stream.tell(), "count": len(attrs)}
            for attr in attrs:
                field_counts.update(name for name, value in attr["values"].items() if value["status"] == "FOUND")
                stream.write((json.dumps(attr, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
            role_attrs = [attr for attr in attrs if "semantic_role" in attr["values"]]
            role_docs.append({**node, "attributes": role_attrs})

    decisions = relate(role_docs)
    edges = [edge for edge in decisions if edge["status"] == "SUPPORTED"]
    other = [edge for edge in decisions if edge["status"] != "SUPPORTED"]
    connected_ids = {edge[key] for edge in edges for key in ("source_id", "target_id")}
    review_ids = {edge[key] for edge in other if edge["status"] == "NEEDS_REVIEW"
                  for key in ("source_id", "target_id")}
    for node in nodes:
        if node["document_id"] in connected_ids:
            node["relation_status"] = "HAS_RELATION"
        elif node["document_id"] in review_ids:
            node["relation_status"] = "NEEDS_REVIEW"
        elif node["status"] != "EXTRACTED":
            node.update(relation_status="INSUFFICIENT_DATA", relation_reason=node["reason"])
        elif not node["number"]:
            node.update(relation_status="INSUFFICIENT_DATA", relation_reason="DOCUMENT_NUMBER_UNRESOLVED")
        else:
            node.update(relation_status="NO_RELATION_FOUND", relation_reason="NO_SUPPORTED_EDGE_IN_RULE_SCOPE")

    output_metadata = {"schema_version": "1.0", "corpus_snapshot_sha256": snapshot.hexdigest()}
    stats = {
        **output_metadata,
        "files": len(paths), "files_read": len(paths) - statuses["READ_ERROR"],
        "files_passed": statuses["EXTRACTED"],
        "status_counts": dict(statuses),
        "failure_reasons": dict(Counter(n["reason"] for n in nodes if "reason" in n)),
        "parser_status_counts": dict(Counter(n["parser_status"] for n in nodes if "parser_status" in n)),
        "attribute_structure_counts": dict(Counter(n.get("attribute_structure", "READ_ERROR") for n in nodes)),
        "files_with_attached_attributes": sum(n.get("attached_attribute_records", 0) > 0 for n in nodes),
        "attached_attribute_records": sum(n.get("attached_attribute_records", 0) for n in nodes),
        "attachment_status_counts": dict(Counter(c["status"] for n in nodes for c in n.get("attachment_components", []))),
        "metadata_status_counts": dict(Counter(n["metadata_status"] for n in nodes)),
        "corpus_attribute_records": sum(n["attributes_count"] for n in nodes),
        "field_counts": dict(sorted(field_counts.items())),
        "edges": len(edges), "other_decisions": dict(Counter(edge["status"] for edge in other)),
        "file_relation_counts": dict(Counter(n["relation_status"] for n in nodes)),
    }
    write_json(output / "review-candidates.json", review_records)
    stats["review_candidate_records"] = len(review_records)
    stats["files_with_review_candidates"] = sum(n.get("review_candidate_count", 0) > 0 for n in nodes)
    write_json(output / "nodes.json", nodes)
    write_json(output / "relations.json", {**output_metadata, "edges": edges, "other_decisions": other})
    write_json(output / "statistics.json", stats)
    if corpus_binding:
        require_binding(corpus_binding, capture_binding(corpus, catalog_path))
        write_json(output / "attribute-index.json", {
            **output_metadata, "corpus_binding": corpus_binding, "documents": attribute_index,
        })
    cases = validate_cases(decisions, fixture, corpus) if fixture else []
    if cases:
        write_json(output / "cases.json", cases)
    return stats, cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path, default=DATA / "lightrag")
    parser.add_argument("--catalog", type=Path, default=DATA / "ung_vien_dan_su.csv")
    parser.add_argument("--no-catalog", action="store_true")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--verify-cases", type=Path, nargs="?", const=DEFAULT_FIXTURE)
    args = parser.parse_args()
    try:
        stats, cases = run(args.corpus, None if args.no_catalog else args.catalog,
                           args.output_dir, args.verify_cases)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(stats, ensure_ascii=False))
    for case in cases:
        print(f"{case['case']}: {'PASS' if case['passed'] else 'FAIL'}")
    return 0 if all(case["passed"] for case in cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
