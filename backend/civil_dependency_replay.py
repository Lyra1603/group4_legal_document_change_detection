"""Re-evaluate frozen NEEDS_REVIEW directions. No candidate resampling."""
import argparse
from collections import Counter
import csv
import gzip
import json
from pathlib import Path

from .app.context.civil_scope import annotate
from .app.context.civil_dependencies import assess
from .app.context.corpus_snapshot import capture_binding
from .civil_semantic_cli import DATA, filesystem_path


def replay(source, output, corpus, catalog):
    summary = json.loads((source/"summary.json").read_text(encoding="utf8"))
    snapshot = capture_binding(filesystem_path(corpus),catalog)
    if snapshot["snapshot_id"] != summary["snapshot"]:
        raise ValueError("CORPUS_SNAPSHOT_MISMATCH")
    docs = json.loads((source/"documents.json").read_text(encoding="utf8"))
    hashes = {x["path"]:x["sha256"] for x in snapshot["files"]}
    rows = {}
    with (source/"decisions.jsonl").open(encoding="utf8") as stream:
        for line in stream:
            d = json.loads(line)
            if d["status"] == "NEEDS_REVIEW":
                rows[d["source"],d["target"]] = d
    if len(rows) != summary["decisions"]["NEEDS_REVIEW"]:
        raise ValueError("DIRECTION_COUNT_MISMATCH")
    wanted = {k for pair in rows for k in pair}
    records = {}
    with gzip.open(source/"atoms.jsonl.gz","rt",encoding="utf8") as stream:
        for line in stream:
            atom = json.loads(line)
            k = atom["id"]
            if k in wanted:
                doc = docs[atom["document_id"]]
                if k in records or hashes[doc["path"]] != atom["version"] or doc["version"] != atom["version"]:
                    raise ValueError("AMBIGUOUS_OR_CHANGED_ATOM")
                records[k] = annotate(atom,doc)
    if wanted != records.keys():
        raise ValueError("MISSING_ATOMS")
    output.mkdir(parents=True, exist_ok=False)
    results, reasons, before, after = Counter(),Counter(),Counter(),Counter()
    def rules(row):
        return [m["rule"] for m in row["matches"]]
    with (output/"comparison.csv").open("w",encoding="utf-8-sig",newline="") as f, (
            output/"decisions.jsonl").open("w",encoding="utf8") as out:
        writer = csv.writer(f)
        writer.writerow(["source","target","old_rules","new_rules","new_status","reasons","excluded","source_quote","target_quote"])
        for (x,y),old in rows.items():
            a,b = records[x],records[y]
            new = assess(a,b)
            if new["versions"] != old["versions"]:
                raise ValueError("DECISION_VERSION_MISMATCH")
            results[new["status"]] += 1
            if new["status"] == "REJECTED":
                reasons.update(new["reasons"])
            before.update(rules(old))
            after.update(rules(new))
            out.write(json.dumps(new,ensure_ascii=False)+"\n")
            writer.writerow([x,y,",".join(rules(old)),",".join(rules(new)),new["status"],
                             ",".join(new["reasons"]),json.dumps(new["excluded"]),a["quote"],b["quote"]])
    report = dict(snapshot=summary["snapshot"], directions=len(rows),atoms=len(records),
                  decisions=results,first_exclusion=reasons,before=before,after=after)
    (output/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,required=True)
    parser.add_argument("--output-dir",type=Path,required=True)
    args = parser.parse_args()
    print(json.dumps(replay(args.source,args.output_dir,DATA/"lightrag",DATA/"ung_vien_dan_su.csv")))
