"""Classify unparsed sources and export reproducible evidence for structure review."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from .civil_semantic_cli import filesystem_path, write_json
from .app.context.numbered_provisions import extract_numbered_attributes, AMENDMENT
from .app.document_processing.parser.legal_structure_parser import parse_docx


def run(baseline, output):
    root = Path(__file__).resolve().parents[1]
    corpus = filesystem_path(root / "data/legal-dataset-study/data/lightrag")
    nodes = json.loads((baseline / "nodes.json").read_text(encoding="utf-8"))
    rows=[]
    verified=0
    for n in nodes:
        if n.get("reason") != "NO_PARSED_ARTICLES" or not n.get("review_candidate_count"): continue
        path=corpus/n["path"]
        if sha256(path.read_bytes()).hexdigest()!=n["version_sha256"]: raise ValueError("SOURCE_CHANGED")
        tree=parse_docx(path,n["document_id"])
        blocks={b["source_ref"]:b for b in tree["source_blocks"]}
        attrs=list(extract_numbered_attributes(tree,n["document_id"]))
        for a in attrs:
            for v in a["values"].values():
                if v["status"]=="FOUND":
                    assert blocks[a["source_ref"]]["text"][v["start"]:v["end"]]==v["value"]
                    verified+=1
        text="\n".join(b["text"] for b in tree["source_blocks"])
        table_chars=sum(len(b["text"]) for b in tree["source_blocks"] if b["kind"]=="TABLE")
        category=("SOURCE_BODY_SUPPORTED" if attrs else "TABLE_DOMINANT" if table_chars>len(text)/2 else "AMENDMENT_REVIEW" if any(AMENDMENT.match(line) for line in text.splitlines()) else "SHORT_SOURCE_REVIEW" if len(text)<1000 else "STRUCTURE_REVIEW")
        rows.append(dict(path=n["path"],document_id=n["document_id"],version_sha256=n["version_sha256"],category=category,source_characters=len(text),table_characters=table_chars,attributes=len(attrs),fields=sorted({k for a in attrs for k,v in a["values"].items() if v["status"]=="FOUND"}),examples=attrs[:2],verification="SOURCE_SPANS_CHECKED_LEGAL_STATUS_NOT_VERIFIED"))
    output.mkdir(parents=True,exist_ok=False)
    write_json(output/"classification.json",rows)
    sample=[r for r in rows if r["category"]=="SOURCE_BODY_SUPPORTED"][:20]
    write_json(output/"sample-20.json",sample)
    summary=dict(files=len(rows),categories=dict(Counter(r["category"] for r in rows)),verified_value_spans=verified,sample_files=len(sample))
    write_json(output/"summary.json",summary)
    print(json.dumps(summary))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--output-dir",type=Path,required=True)
    a=p.parse_args();run(a.baseline,a.output_dir)
