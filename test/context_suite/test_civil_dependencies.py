import unittest
from backend.app.context.civil_atoms import atoms
from backend.app.context.civil_dependencies import assess, SIGNALS


def make(text, doc="a", offset=7):
    record = dict(document_id=doc, source_ref="block:1", start=offset, end=offset+len(text),
                  id=doc, article="5", quote=text, values={})
    node = dict(document_id=doc, version_sha256=doc, metadata_status="MATCHED", parser_status="SUCCESS")
    return list(atoms(record, node))


def pair(left, right):
    return assess(make(left)[0], make(right, "b")[0])


EXAMPLES = [
    ("Bên mua phải đặt cọc.", "Đặt cọc là việc giao một khoản tiền."),
    ("Bên mua phải thanh toán.", "Bên mua được xác định là chủ thể thanh toán."),
    ("Bất động sản phải đăng ký.", "Bất động sản bao gồm đất đai."),
    ("Nếu đủ điều kiện thì được đăng ký.", "Điều kiện đăng ký được quy định như sau."),
    ("Bên bán có quyền yêu cầu thanh toán.", "Bên mua có nghĩa vụ trả tiền."),
    ("Bên mua chậm thanh toán phải trả lãi.", "Bên mua phải thanh toán trong 30 ngày."),
    ("Áp dụng mức lãi suất theo thỏa thuận.", "Mức lãi suất là 20%/năm."),
    ("Sau khi hoàn thành đăng ký thì được giao hàng.", "Thủ tục đăng ký gồm các bước sau."),
    ("Quyền phát sinh khi đăng ký.", "Thời điểm đăng ký được xác lập khi nhận hồ sơ."),
    ("Chậm trả tiền phải trả lãi.", "Bên mua phải thanh toán."),
    ("Bên mua phải công chứng.", "Trừ trường hợp công chứng tại nơi cư trú."),
    ("Bên mua phải đăng ký.", "Phạm vi áp dụng đối với đăng ký tại Hà Nội."),
]


class DependencyTests(unittest.TestCase):
    def test_all_rules_require_both_sources(self):
        self.assertEqual(len(SIGNALS), len(EXAMPLES))
        for i,(left,right) in enumerate(EXAMPLES,1):
            code = f"SD-{i:02}"
            with self.subTest(rule=code):
                decision = pair(left,right)
                self.assertEqual(decision["status"], "NEEDS_REVIEW")
                self.assertIn("CHECK_LEGAL_VERSION",decision["reasons"])
                m = next(m for m in decision["matches"] if m["rule"] == code)
                for side, text in (("dependent",left),("basis",right)):
                    marker = m[side]
                    self.assertEqual(text[marker["start"]-7:marker["end"]-7],marker["raw"])

    def test_split_preserves_coordinates(self):
        text = "Bên mua phải thanh toán trong 30 ngày và thông báo cho bên bán trong 5 ngày làm việc."
        first, second = make(text)
        self.assertEqual(first["fields"]["activity"]["normalized"],"PAYMENT")
        self.assertEqual(second["fields"]["activity"]["normalized"],"NOTIFY")
        self.assertEqual(second["fields"]["actor"]["normalized"],"BUYER")
        self.assertTrue(second["fields"]["modality"]["inherited"])
        self.assertEqual(second["fields"]["counterparty_candidate"]["normalized"],"SELLER")
        self.assertEqual([q["unit"]["normalized"] for a in (first,second) for q in a["quantities"]],["ngày","ngày làm việc"])
        for a in (first,second):
            self.assertEqual(a["quote"],text[a["start"]-7:a["end"]-7])
            for field in a["fields"].values():
                self.assertEqual(text[field["start"]-7:field["end"]-7],field["raw"])

    def test_blds_357_fixture(self):
        # Dataset 95942, article 357(1), short source excerpt.
        a = make("Trường hợp bên có nghĩa vụ chậm trả tiền thì bên đó phải trả lãi")[0]
        self.assertIn("PAYMENT",{t["normalized"] for t in a["concepts"]})
        self.assertEqual(a["fields"]["legal_consequence"]["raw"],"phải trả lãi")

    def test_direction(self):
        a,b = EXAMPLES[5]
        self.assertNotIn("SD-06",[m["rule"] for m in pair(b,a)["matches"]])
        self.assertEqual(pair(a,"Bên mua phải thông báo trong 30 ngày.")["status"],"REJECTED")
        amount = pair(a,"Bên mua phải thanh toán trong 30 triệu đồng.")
        self.assertEqual([m["rule"] for m in amount["matches"]], ["SD-10"])
        self.assertEqual(pair("Bên mua chậm thanh toán.", "Bên mua phải thanh toán trong 30 triệu đồng.")["status"], "REJECTED")

    def test_source_guards(self):
        a,b = EXAMPLES[5]
        self.assertEqual(assess(make(a)[0],make(b)[0])["status"],"REJECTED")
        self.assertEqual(make("Bổ sung Điều 5 như sau: “Bên mua phải thanh toán.”"),[])
        self.assertEqual(pair("Bên mua phải thanh toán.","Bên mua phải thanh toán.")["status"],"REJECTED")

    def test_conflicts(self):
        a = make("Bên mua chậm thanh toán theo hợp đồng mua bán.")[0]
        b = make("Bên vay phải trả tiền theo hợp đồng vay trong 30 ngày.","b")[0]
        a.update(effective_from="01/01/2025")
        b.update(effective_to="01/01/2024")
        d = assess(a,b)
        self.assertIn("NO_CONFIRMED_OVERLAP",d["reasons"])
        self.assertIn("CHECK_TRANSACTION",d["reasons"])

    def test_different_concepts(self):
        for a,b in [("ký quỹ","đặt cọc"),("công chứng","chứng thực"),("động sản","bất động sản")]:
            self.assertEqual(pair("Phải "+a,b+" là việc giao tài sản.")["status"],"REJECTED")

    def test_version_verified_only_routes_to_llm(self):
        a,b = [make(text,doc)[0] for text,doc in zip(EXAMPLES[5],"ab")]
        for atom in (a,b):
            atom.update(effective_from="2020-01-01",legal_version_verified=True)
        self.assertEqual(assess(a,b)["status"],"NEEDS_LLM")
        self.assertIn("CHECK_NEGATION",pair(EXAMPLES[5][0],"Bên mua không phải thanh toán trong 30 ngày.")["reasons"])

    def test_snapshot_and_input_pairs(self):
        import json
        import tempfile
        from pathlib import Path
        from backend.civil_dependency_cli import audit
        from backend.app.context.corpus_snapshot import capture_binding
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            corpus = root / "corpus"
            corpus.mkdir()
            catalog = root / "catalog.csv"
            catalog.write_text("id\n1\n2\n",encoding="utf-8")
            for name,text in zip("ab",EXAMPLES[5]):
                (corpus / (name+".docx")).write_text(text,encoding="utf-8")
            binding = capture_binding(corpus,catalog)
            documents, nodes, ids = {}, [], []
            with (root / "attributes.jsonl").open("wb") as stream:
                for item, text, doc in zip(binding["files"],EXAMPLES[5],"ab"):
                    documents[doc] = dict(offset=stream.tell(),count=1)
                    nodes.append(dict(document_id=doc,path=item["path"],number=doc,title=doc,
                                      catalog_effective_from=None,catalog_effective_to=None,
                                      legal_version_verified=False,version_sha256=item["sha256"],
                                      attributes_count=1))
                    record = dict(id=doc,document_id=doc,source_ref="block:1",start=7,
                                  end=7+len(text),quote=text,values={})
                    stream.write((json.dumps(record)+"\n").encode())
                    ids.append(make(text,doc)[0]["id"])
            (root/"attribute-index.json").write_text(json.dumps(dict(corpus_binding=binding,documents=documents)))
            (root/"nodes.json").write_text(json.dumps(nodes))
            pairs = root/"pairs.jsonl"
            pairs.write_text(json.dumps(dict(source=ids[1],target=ids[0])))
            report = audit(root,root/"result",corpus,catalog,pairs)
            self.assertEqual(report["rule_hits"]["SD-06"],1)
            self.assertEqual(sum(report["decisions"].values()),2)
            self.assertEqual(report["verified_edges"],0)
            (corpus/"a.docx").write_text("changed")
            with self.assertRaisesRegex(ValueError,"SNAPSHOT_MISMATCH"):
                audit(root,root/"other",corpus,catalog,pairs)
