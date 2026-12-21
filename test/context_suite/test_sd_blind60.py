"""Frozen paragraph-pair benchmark. No label, commentary or title enters assess()."""
import csv
import json
import unittest
from collections import Counter
from pathlib import Path

from backend.app.context.civil_atoms import atoms
from backend.app.context.civil_dependencies import assess
from backend.app.context.civil_semantic_graph import extract_block

HERE = Path(__file__).parent
DATA = json.loads((HERE / "civil_sd_blind60.json").read_text(encoding="utf8"))


def extract(ref):
    source = DATA["documents"][ref[0]]
    block = DATA["paragraphs"][ref]
    text = block["quote"]
    doc = source["id"]
    record = dict(id=doc + ":" + ref, document_id=doc, source_ref=ref, quote=text,
                  start=0, end=len(text), values=extract_block(text, 0))
    return list(atoms(record, dict(document_id=doc, version_sha256=source["version"])))


def evaluate():
    parsed = {ref: extract(ref) for ref in DATA["paragraphs"]}

    def rules(left, right):
        return sorted({m["rule"] for a in left for b in right
                       for m in assess(a, b)["matches"]})

    for row in DATA["cases"]:
        a, b = parsed[row["source"]], parsed[row["basis"]]
        forward = rules(a, b)
        yield dict(**row, extracted=bool(a and b), hit=row["rule"] in forward,
                   forward=" ".join(forward), reverse=" ".join(rules(b, a)))


class FrozenSample(unittest.TestCase):
    def test_groups(self):
        rows = list(evaluate())
        self.assertEqual(len({(r["source"], r["basis"]) for r in rows}), 60)
        expected = {(f"SD-{n:02}", status): (3 if status else 2)
                    for n in range(1, 13) for status in (True, False)}
        self.assertEqual(Counter((r["rule"], r["positive"]) for r in rows), expected)
        for r in rows:
            self.assertNotEqual(r["source"][0], r["basis"][0])
            for key in ("source", "basis"):
                self.assertTrue(DATA["paragraphs"][r[key]]["quote"].strip())

    def test_disjoint(self):
        old = json.loads((HERE / "civil_sd_holdout.json").read_text(encoding="utf8"))
        excluded = set(old["documents"]) | set(old["excluded_ids"])
        for d in DATA["documents"].values():
            self.assertNotIn(d["id"], excluded)
            self.assertEqual(len(d["version"]), 64)

    def test_source_paragraphs(self):
        from hashlib import sha256
        from docx import Document
        from backend.civil_semantic_cli import filesystem_path
        folder = HERE.parents[1] / "data/legal-dataset-study/data/lightrag"
        if not all((folder / d["path"]).is_file() for d in DATA["documents"].values()):
            self.skipTest("Source DOCX files unavailable")
        for code, meta in DATA["documents"].items():
            path = filesystem_path(folder / meta["path"])
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), meta["version"])
            paragraphs = Document(path).paragraphs
            for ref, item in DATA["paragraphs"].items():
                if ref[0] == code:
                    self.assertEqual(paragraphs[item["paragraph"]].text.strip(), item["quote"])


def report(path):
    rows = list(evaluate())
    for r in rows:
        for field in ("source", "basis"):
            ref = r[field]
            r[field + "_number"] = DATA["documents"][ref[0]]["number"]
            r[field + "_quote"] = DATA["paragraphs"][ref]["quote"]
    with Path(path).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    print(Counter((r["positive"], r["extracted"], r["hit"], bool(r["forward"]),
                   bool(r["reverse"])) for r in rows))


if __name__ == "__main__":
    report("sd60.csv")
