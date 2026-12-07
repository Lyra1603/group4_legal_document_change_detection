"""Compare source-grounded attribute coverage on a reproducible 30-file review sample."""
import argparse
from hashlib import sha256
from collections import defaultdict, Counter
import json
from pathlib import Path
import subprocess
from .app.context.civil_semantic_graph import extract_attributes, extract_block
from .app.context.numbered_provisions import extract_numbered_attributes
from .app.document_processing.parser.legal_structure_parser import parse_docx


def run(baseline, output, baseline_revision):
    root = Path(__file__).resolve().parents[1]
    corpus = root / "data/legal-dataset-study/data/lightrag"
    nodes = json.loads((baseline / "nodes.json").read_text(encoding="utf-8"))
    fields = defaultdict(set)
    for line in (baseline / "attributes.jsonl").open(encoding="utf-8"):
        row = json.loads(line)
        fields[row["document_id"]].update(k for k,v in row["values"].items() if v["status"] == "FOUND")
    groups = {
        "NO_PARSED_ARTICLES": [n for n in nodes if n.get("reason") == "NO_PARSED_ARTICLES"],
        "NO_ATTRIBUTE_PATTERN_MATCH": [n for n in nodes if n.get("reason") == "NO_ATTRIBUTE_PATTERN_MATCH"],
        "ONE_FIELD": [n for n in nodes if len(fields[n["document_id"]]) == 1],
    }
    old = {}
    source = subprocess.check_output(["git", "show", f"{baseline_revision}:backend/app/context/civil_semantic_graph.py"], cwd=root).decode("utf-8")
    exec(compile(source, "baseline_attributes", "exec"), old)
    rows = []
    for group, candidates in groups.items():
        for node in sorted(candidates, key=lambda n:n["path"])[:10]:
            source_path = corpus / node["path"]
            if sha256(source_path.read_bytes()).hexdigest() != node["version_sha256"]:
                raise ValueError("BASELINE_SOURCE_CHANGED: " + node["path"])
            tree = parse_docx(source_path, node["document_id"])
            before = list(old["extract_attributes"](tree, node["document_id"], node["number"]))
            after = list(extract_attributes(tree, node["document_id"], node["number"]))
            fallback = list(extract_numbered_attributes(tree, node["document_id"]))
            after.extend(fallback)
            def values(records):
                return {(r["source_ref"],k,v["start"],v["end"],v["value"]) for r in records for k,v in r["values"].items() if v["status"] == "FOUND"}
            gained = sorted(values(after)-values(before))
            excluded = []
            covered = defaultdict(list)
            for row in after: covered[row["source_ref"]].append((row["start"],row["end"]))
            for block in tree["source_blocks"]:
                for field,value in extract_block(block["text"]).items():
                    if value["status"] != "FOUND": continue
                    if not any(a <= value["start"] and value["end"] <= b for a,b in covered[block["source_ref"]]):
                        excluded.append(dict(field=field, source_ref=block["source_ref"], block_kind=block["kind"], **value))
            reason = "SOURCE_BODY_SUPPORTED" if fallback else "STRUCTURE_UNSUPPORTED" if not tree["articles"] else "EXCLUDED_SOURCE_SCOPE" if excluded else "VOCABULARY_OR_NO_EXPLICIT_PATTERN"
            rows.append(dict(group=group,path=node["path"],document_id=node["document_id"],snapshot=node["version_sha256"],parser_status=tree["status"],warnings=tree["warnings"],source_characters=sum(len(b["text"]) for b in tree["source_blocks"]),before_fields=sorted({v[1] for v in values(before)}),after_fields=sorted({v[1] for v in values(after)}),gained=[dict(source_ref=v[0],field=v[1],start=v[2],end=v[3],value=v[4]) for v in gained],excluded_pattern_evidence=excluded[:5],diagnosis=reason,review_status="NEEDS_HUMAN_REVIEW"))
    output.mkdir(parents=True,exist_ok=False)
    (output/"review.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
    summary=dict(files=len(rows),groups=dict(Counter(r["group"] for r in rows)),improved=sum(bool(r["gained"]) for r in rows),diagnoses=dict(Counter(r["diagnosis"] for r in rows)),note="Pattern coverage diagnostics, not legal correctness or source completeness verification.")
    (output/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(summary))

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--output-dir",type=Path,required=True)
    p.add_argument("--baseline-revision",default="06504d7")
    args=p.parse_args()
    run(args.baseline,args.output_dir,args.baseline_revision)
