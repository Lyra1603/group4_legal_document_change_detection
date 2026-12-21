"""Offline SD audit from the existing knowledge export. No graph mutations."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path

from .app.context.civil_atoms import atoms, ACTORS
from .app.context.civil_dependencies import assess, signals
from .app.context.corpus_snapshot import capture_binding, require_binding
from .civil_semantic_cli import DATA, filesystem_path


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n"


def audit(source, output, corpus, catalog, pairs=None):
    source, output = Path(source), Path(output)
    index = json.loads((source / "attribute-index.json").read_text(encoding="utf-8"))
    binding = index["corpus_binding"]
    require_binding(binding, capture_binding(filesystem_path(corpus), catalog))
    hashes = {row["path"]:row["sha256"] for row in binding["files"]}
    nodes = json.loads((source / "nodes.json").read_text(encoding="utf-8"))
    with catalog.open(encoding="utf-8-sig", newline="") as stream:
        metadata = {"dataset:"+row["id"]:row for row in csv.DictReader(stream)}
    docs = {}
    for node in nodes:
        doc = node["document_id"]
        if doc in docs or node["path"] not in hashes or hashes[node["path"]] != node["version_sha256"]:
            raise ValueError("NODE_SOURCE_MISMATCH")
        row = metadata.get(doc, {})
        docs[doc] = dict(number=node["number"], path=node["path"], title=node["title"],
                         document_type=row.get("loai_van_ban"), issuer=row.get("co_quan_ban_hanh"),
                         legal_domain=row.get("linh_vuc"), legal_status=row.get("tinh_trang_hieu_luc"),
                         effective_from=node["catalog_effective_from"], effective_to=node["catalog_effective_to"],
                         legal_version_verified=node["legal_version_verified"], version=node["version_sha256"])
    if len(docs) != len(hashes):
        raise ValueError("INCOMPLETE_SNAPSHOT")
    requested = set()
    if pairs:
        for line in pairs.read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                pair = json.loads(line)
                requested.add(tuple(sorted((pair["source"], pair["target"]))))
    wanted = {item for pair in requested for item in pair}
    output.mkdir(parents=True, exist_ok=False)
    counts, fields, roles, matched, statuses = (Counter() for _ in range(5))
    selected, sample = {}, defaultdict(dict)
    with (source / "attributes.jsonl").open("rb") as stream, gzip.open(
            output / "atoms.jsonl.gz", "wt", encoding="utf-8") as out:
        for node in nodes:
            doc = node["document_id"]
            location = index["documents"][doc]
            if stream.tell() != location["offset"] or location["count"] != node["attributes_count"]:
                raise ValueError("INVALID_ATTRIBUTE_INDEX")
            seen = set()
            for _ in range(location["count"]):
                record = json.loads(stream.readline())
                if record["document_id"] != doc:
                    raise ValueError("ATTRIBUTE_DOCUMENT_MISMATCH")
                if set(record["values"]) == {"semantic_role"}:
                    continue  # extra composite endpoint already covered by the sentence fragments
                for atom in atoms(record, {**node, "issuer": docs[doc]["issuer"]}):
                    key = atom["id"]
                    if key in seen:
                        continue
                    seen.add(key)
                    atom.update({k:docs[doc][k] for k in ("number","effective_from","effective_to","legal_version_verified")})
                    fields.update(atom["fields"].keys())
                    counts["quantities"] += len(atom["quantities"])
                    counts["with_concepts"] += bool(atom["concepts"])
                    out.write(encode(atom))
                    if key in wanted:
                        selected[key] = atom
                    for direction, rules in enumerate(signals(atom)):
                        for rule in rules:
                            roles[rule+(":basis" if direction else ":dependent")] += 1
                            if pairs:
                                continue
                            if ":" in rule:
                                bucket = sample[rule.split(":")[0], rule, direction]
                                if len(bucket) < 3:
                                    bucket.setdefault(doc, atom)
                                continue
                            for term in atom["concepts"]:
                                anchor = term["normalized"]
                                if anchor.startswith("SD-"):
                                    continue
                                if (anchor in ACTORS) != (rule == "SD-02"):
                                    continue
                                bucket = sample[rule,anchor,direction]
                                if len(bucket) < 3:
                                    bucket.setdefault(doc, atom)
            counts["documents_with_atoms"] += bool(seen)
            counts["atoms"] += len(seen)
        if stream.read(1):
            raise ValueError("TRAILING_ATTRIBUTES")
    if wanted - selected.keys():
        raise ValueError("UNKNOWN_ATOM_ID")
    if not pairs:
        # Bounded smoke test only: first three distinct documents per rule, anchor and role.
        for (rule,anchor,direction), bucket in list(sample.items()):
            if direction:
                continue
            for a in bucket.values():
                for b in sample.get((rule,anchor,1), {}).values():
                    if a["document_id"] != b["document_id"]:
                        selected[a["id"]], selected[b["id"]] = a,b
                        requested.add(tuple(sorted((a["id"],b["id"]))))
    with (output / "decisions.jsonl").open("w",encoding="utf-8") as out:
        for left,right in sorted(requested):
            for x,y in ((left,right),(right,left)):
                decision = assess(selected[x], selected[y])
                statuses[decision["status"]] += 1
                matched.update(m["rule"] for m in decision["matches"])
                out.write(encode(decision))
    require_binding(binding, capture_binding(filesystem_path(corpus), catalog))
    report = dict(snapshot=binding["snapshot_id"], documents=len(docs), counts=counts,
                  fields=fields, signals=roles, mode="INPUT_PAIRS" if pairs else "BOUNDED_SAMPLE",
                  pairs=len(requested), decisions=statuses, rule_hits=matched, verified_edges=0)
    (output / "documents.json").write_text(encode(docs),encoding="utf-8")
    (output / "summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--knowledge-results", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, default=DATA / "lightrag")
    parser.add_argument("--catalog", type=Path, default=DATA / "ung_vien_dan_su.csv")
    parser.add_argument("--pairs", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.knowledge_results, args.output_dir, args.corpus, args.catalog, args.pairs)))
