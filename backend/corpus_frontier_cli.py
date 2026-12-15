"""Compare corpus graph runs and export an acquisition queue."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from .app.context.corpus_document_graph import GRAPH_FILENAME
from .app.context.corpus_frontier import FIELDS, frontier_rows


def read_run(directory):
    graph = json.loads((directory / GRAPH_FILENAME).read_text(encoding="utf-8"))
    report = json.loads((directory / "build-report.json").read_text(encoding="utf-8"))
    rows = frontier_rows(report["needs_review"])
    nodes = {node["id"]: node for node in graph["nodes"]}
    readable_links = set()
    for edge in graph["edges"]:
        source = nodes[edge["source_id"]]
        target = nodes[edge["target_id"]]
        if target["full_text_status"] == "AVAILABLE" and target.get("number"):
            readable_links.add((source["id"], target["number"], edge["relation"]))
    pending_links = {}
    for item in report["needs_review"]:
        if item.get("relation"):
            for number in item.get("mentioned_numbers", []):
                key = (number, item["reason"])
                pending_links.setdefault(key, set()).add((item["source_id"], number, item["relation"]))
    return rows, readable_links, pending_links


def compare(before, after, readable_links, pending_links):
    old = {(row["target_number"], row["reason"]): row for row in before}
    new = {(row["target_number"], row["reason"]): row for row in after}
    ambiguous = {number for number, reason in new if reason == "AMBIGUOUS_DOCUMENT_NUMBER"}
    for key in sorted(old.keys() | new.keys()):
        number, _ = key
        if key in old and key in new:
            status = "STILL_PRESENT"
        elif key in new:
            status = "NEW"
        elif old[key]["action"] == "ACQUIRE_SOURCE" and number in ambiguous:
            status = "NOW_AMBIGUOUS"
        elif old[key]["action"] == "ACQUIRE_SOURCE" and pending_links.get(key) and pending_links[key] <= readable_links:
            status = "LINKED_TO_READABLE_DOCX"
        else:
            status = "NO_LONGER_REPORTED"
        yield {**(new.get(key) or old[key]), "change": status}


def write_csv(path, rows, fields):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current", required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    current, links, _ = read_run(args.current)
    queue = sorted((row for row in current if row["action"] == "ACQUIRE_SOURCE"),
                   key=lambda row: (not row["candidate_dataset_ids"], -row["change_source_documents"],
                                    -row["source_documents"], row["target_number"]))
    changes = None
    if args.previous:
        previous, _, pending = read_run(args.previous)
        changes = list(compare(previous, current, links, pending))
    args.output_dir.mkdir(parents=True, exist_ok=False)
    write_csv(args.output_dir / "acquisition-queue.csv", queue, FIELDS)
    print(f"Acquisition queue: {len(queue)} rows")
    if changes is not None:
        write_csv(args.output_dir / "frontier-changes.csv", changes, (*FIELDS, "change"))
        print(json.dumps(dict(Counter(row["change"] for row in changes))))


if __name__ == "__main__":
    main()
