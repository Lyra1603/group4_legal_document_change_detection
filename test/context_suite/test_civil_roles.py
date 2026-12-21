"""Offline checks of typed roles and retrieval, without injecting reference labels."""
import unittest

from backend.app.context.civil_dependencies import assess
from backend.app.context.civil_rank import roles
from test.context_suite.test_civil_dependencies import make, pair
from test.context_suite.test_sd_holdout import holdout


class CivilRoleTests(unittest.TestCase):
    def test_source_bound_direction(self):
        a = make("Người dân phải nộp lệ phí đăng ký.")[0]
        b = make("Miễn lệ phí đăng ký cho hộ nghèo.", "b")[0]
        self.assertTrue(set(roles(a)["requires"]) & set(roles(b)["provides"]))
        result = assess(a, b)
        self.assertIn("CHECK_ROLE_SCOPE", result["reasons"])
        self.assertEqual(result["status"], "NEEDS_REVIEW")
        self.assertFalse(assess(b, a)["matches"])
        for doc, side in [(a, "dependent"), (b, "basis")]:
            span = result["matches"][0][side]
            self.assertEqual(span["raw"], doc["quote"][span["start"]-7:span["end"]-7])

    def test_fee_is_not_service_charge(self):
        for text in ["Không phải nộp lệ phí đăng ký.", "Phải nộp phí cung cấp thông tin."]:
            self.assertFalse(pair(text, "Miễn lệ phí đăng ký cho tổ chức.")["matches"])

    def test_limit_needs_distinct_loss_kind(self):
        a = "Bồi thường thiệt hại về người theo mức trách nhiệm bảo hiểm."
        b = "Mức trách nhiệm bảo hiểm đối với thiệt hại về người là 100 triệu đồng."
        self.assertTrue(pair(a,b)["matches"])
        self.assertFalse(pair(a,b.replace("về người","về tài sản"))["matches"])
        self.assertFalse(pair("Trong phạm vi mức trách nhiệm bảo hiểm, phải bồi thường.", b)["matches"])

    def test_reviewed_pairs(self):
        for row in holdout():
            with self.subTest(rule=row["rule"]):
                if row["rule"] != "SD-07":
                    self.assertIn(row["rule"], row["forward"]["rules"])
                self.assertFalse(row["negative"]["rules"])
                self.assertFalse(row["reverse"]["rules"])
