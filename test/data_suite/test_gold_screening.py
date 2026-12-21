import csv
import json
import unittest
from pathlib import Path

from data.gold.screen_candidates import paragraphs, compare


class ScreeningTests(unittest.TestCase):
    def test_empty_html(self):
        self.assertEqual(paragraphs("<body><p>\u200b</p></body>"), [])
        self.assertEqual(paragraphs("<p></p><p>Điều 1</p>"), [{"p": 2, "text": "Điều 1"}])

    def test_separate_instruction_number(self):
        result = list(compare(paragraphs("<p>Điều 1. A</p><p>Điều 2. B</p>"), [],
                              paragraphs("<p>Điều 1. Bãi bỏ Điều 2</p>")))
        self.assertFalse(result[0]["possible_s"])
        self.assertEqual(result[1]["possible_s"][0]["p"], 1)

    def test_inventory(self):
        root = Path(__file__).resolve().parents[2] / "data/gold/screening"
        with (root / "inventory.csv").open(encoding="utf8") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 45)
        for row in rows:
            item = json.loads((root / (row["vbhn_id"] + ".json")).read_bytes())
            self.assertEqual(item["status"], "MISSING_SOURCE")
            self.assertIn("vbhn", item["missing"])
            self.assertEqual(item["article_candidates"], [])
            for role in ("v1", "s", "vbhn"):
                self.assertEqual(item["metadata"][role + "_id"], row[role + "_id"])
                self.assertEqual(role in item["missing"], row[role + "_p"] == "0")
