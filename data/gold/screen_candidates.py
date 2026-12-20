"""Prepare evidence for independent annotation. Never writes the gold manifest."""
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from lxml import html

ROOT = Path(__file__).resolve().parents[2]
SHA = "69c5b99c7e22bd14075ebc60e8d216e9eb35c4f1ab28bfc4c0bc38a87de45aab"
ARTICLE = re.compile(r"^Điều\s+(\d+[a-z]?)\b", re.I)
ACTION = re.compile(r"sửa đổi|bổ sung|bãi bỏ|thay thế|hủy bỏ|được sửa", re.I)
ROLES = ("v1", "s", "vbhn")


def paragraphs(raw):
    return [{"p": i, "text": p.text_content()} for i, p in
            enumerate(html.fromstring(raw).xpath("//p"), 1) if any(c.isalnum() for c in p.text_content())]


def articles(blocks):
    result = {}
    section = None
    for block in blocks:
        match = ARTICLE.match(block["text"].strip())
        if match:
            section = []
            result.setdefault(match[1].lower(), []).append(section)
        if section is not None:
            section.append(block)
    return result


def compare(before, after, instructions):
    left, right = articles(before), articles(after)
    for key in dict.fromkeys([*left, *right]):
        a, b = left.get(key, []), right.get(key, [])
        if len(a) == len(b) == 1 and [p["text"] for p in a[0]] == [p["text"] for p in b[0]]:
            continue
        pattern = re.compile(r"\bĐiều\s+" + re.escape(key) + r"\b", re.I)
        hits = [p for p in instructions if pattern.search(
            re.sub(r"^Điều\s+\d+[a-z]?[.:]\s*", "", p["text"].strip(), flags=re.I))]
        yield {"article": key, "possible_s": hits,
               "v1_ranges": [[s[0]["p"], s[-1]["p"]] for s in a],
               "vbhn_ranges": [[s[0]["p"], s[-1]["p"]] for s in b]}


def main(path):
    import pyarrow.parquet as pq

    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != SHA:
            raise ValueError("Unexpected content.parquet")
    with (ROOT / "runtime/gold-candidates.csv").open(encoding="utf-8-sig") as stream:
        rows = [r for r in csv.DictReader(stream) if r["v1_in_civil"] == "1"
                ]
    ids = {r[k + "_id"] for r in rows for k in ROLES}
    sources = {}
    for batch in pq.ParquetFile(path).iter_batches(512, columns=["id", "content_html"]):
        for identity, raw in zip(*[c.to_pylist() for c in batch.columns]):
            key = str(identity)
            if key in ids and raw and raw.strip():
                if key in sources:
                    raise ValueError(f"Duplicate {key}")
                sources[key] = paragraphs(raw)
    out = Path(__file__).with_name("screening")
    out.mkdir(exist_ok=True)
    audit = []
    for row in rows:
        docs = {k: sources.get(row[k + "_id"], []) for k in ROLES}
        missing = [k for k in ROLES if not docs[k]]
        audit.append([row[k] for k in ("v1_id","s_id","vbhn_id","v1_number","s_number","vbhn_number","s_in_civil")] + [len(docs[k]) for k in ROLES])
        instructions = [p for p in docs["s"] if ACTION.search(p["text"])]
        changes = [] if missing else list(compare(docs["v1"], docs["vbhn"], instructions))
        evidence = {"status": "MISSING_SOURCE" if missing else "UNREVIEWED",
                    "missing": missing, "metadata": row, "article_candidates": changes,
                    "possible_instructions": instructions}
        target = out / (row["vbhn_id"] + ".json")
        target.write_text(json.dumps(evidence, indent=2, ensure_ascii=False) + "\n",
                          encoding="utf8", newline="\n")
        for k, blocks in docs.items():
            if blocks:
                dest = ROOT / "runtime" / "b2-source" / (row[k + "_id"] + ".json")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(json.dumps(blocks, ensure_ascii=False, indent=2), encoding="utf8")
    with (out / "inventory.csv").open("w", encoding="utf8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("v1_id s_id vbhn_id v1_number s_number vbhn_number s_in_civil v1_p s_p vbhn_p".split())
        writer.writerows(audit)
    print(len(rows), "triples", len(sources), "documents")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
