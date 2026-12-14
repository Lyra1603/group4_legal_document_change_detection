"""Summarize unresolved corpus references for acquisition and review."""
import csv
from collections import defaultdict

ACQUISITION_REASONS = {"TARGET_OUTSIDE_CATALOG", "TARGET_WITHOUT_READABLE_DOCX"}
CHANGE_RELATIONS = {"AMENDS", "SUPPLEMENTS", "REPEALS"}
FIELDS = ("target_number", "reason", "action", "source_documents", "change_source_documents",
          "references", "relations", "candidate_dataset_ids", "sample_source_id",
          "sample_source_ref", "sample_quote")


def frontier_rows(review):
    groups = defaultdict(list)
    for item in review:
        numbers = sorted(set(item.get("mentioned_numbers", []))) or [""]
        for number in numbers:
            groups[number, item["reason"]].append(item)

    rows = []
    for (number, reason), items in groups.items():
        changes = [item for item in items if item.get("relation") in CHANGE_RELATIONS]
        sample = min(changes or items, key=lambda item: item["source_id"])
        evidence = next(iter(sample.get("evidence", [])), {})
        rows.append(dict(
            target_number=number, reason=reason,
            action="ACQUIRE_SOURCE" if number and reason in ACQUISITION_REASONS else "REVIEW",
            source_documents=len({item["source_id"] for item in items}),
            change_source_documents=len({item["source_id"] for item in changes}),
            references=len(items),
            relations="|".join(sorted({item["relation"] for item in items if item.get("relation")})),
            candidate_dataset_ids="|".join(sorted({identity for item in items
                                                  for identity in item.get("candidate_dataset_ids", [])})),
            sample_source_id=sample["source_id"],
            sample_source_ref="|".join(evidence.get("source_refs", [])),
            sample_quote=evidence.get("quote", ""),
        ))
    return sorted(rows, key=lambda row: (
        row["action"] != "ACQUIRE_SOURCE", -row["change_source_documents"],
        -row["source_documents"], row["target_number"], row["reason"],
    ))


def write_frontier(path, review):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(frontier_rows(review))
