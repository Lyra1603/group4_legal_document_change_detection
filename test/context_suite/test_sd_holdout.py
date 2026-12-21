"""Fixed-pair checks. Expected rule IDs and scope notes never enter the classifier."""
from datetime import datetime
import json
from pathlib import Path
import unittest

from backend.app.context.civil_atoms import atoms
from backend.app.context.civil_dependencies import assess
from backend.app.context.civil_semantic_graph import extract_block


def read(name):
    return json.loads(Path(__file__).with_name(name+".json").read_text(encoding="utf8"))


def parse(key, text, meta, start=0):
    doc,block = key.split(":block:")
    rec = dict(id=key,document_id=doc,source_ref="block:"+block,quote=text,
               start=start,end=start+len(text),values=extract_block(text,start))
    node = dict(document_id=doc,version_sha256=meta["version"],issuer=meta["issuer"])
    return list(atoms(rec,node))


def endpoints(held, ref):
    items=[]
    for block in ref["blocks"]:
        key=ref["document"]+":block:"+str(block)
        items.extend(parse(key,held["blocks"][key],held["documents"][ref["document"]]))
    return items


def evaluate_pair(left,right):
    results=[assess(a,b) for a in left for b in right]
    rules=sorted({m["rule"] for result in results for m in result["matches"]})
    reasons=sorted({why for r in results for why in r["reasons"]})
    return dict(rules=rules,reasons=reasons or ["EMPTY_EXTRACTION"])


def holdout():
    held=read("civil_sd_holdout")
    for c in held["cases"]:
        source,basis,contrast=(endpoints(held,c[key]) for key in ("source","basis","contrast"))
        yield dict(rule=c["rule"],forward=evaluate_pair(source,basis),
                   reverse=evaluate_pair(basis,source),negative=evaluate_pair(source,contrast))


def regression():
    for c in read("civil_sd_14"):
        def items(x):
            key,start,_=x["id"].rsplit(":",2)
            return parse(key,x["quote"],x,int(start))
        a,b=items(c["source"]),items(c["basis"])
        yield dict(case=c["case"],rule=c["rule"],forward=evaluate_pair(a,b),reverse=evaluate_pair(b,a))


class ScopeReviewTests(unittest.TestCase):
    def test_reviewed_negatives(self):
        results=list(regression())
        self.assertEqual(len(results),14)
        for row in results:
            with self.subTest(case=row["case"]):
                self.assertEqual(row["forward"]["rules"],[])
                self.assertEqual(row["reverse"]["rules"],[])
                self.assertNotIn("EMPTY_EXTRACTION",row["forward"]["reasons"])

    def test_split_and_labels(self):
        held=read("civil_sd_holdout")
        self.assertEqual([r["rule"] for r in held["cases"]],[f"SD-{i:02}" for i in range(1,13)])
        self.assertFalse(set(held["documents"]) & set(held["excluded_ids"]))
        self.assertFalse(set(held["documents"]) & {v["document_id"] for v in read("civil_scope_cases")["sources"].values()})
        for c in held["cases"]:
            self.assertNotEqual(c["source"]["document"],c["basis"]["document"])
            self.assertNotEqual(c["basis"],c["contrast"])
            for side in ("source","basis","contrast"):
                ref=c[side]
                m=held["documents"][ref["document"]]
                self.assertEqual(len(m["version"]),64)
                for field in ("effective_from","effective_to"):
                    bound=datetime.strptime(m[field],"%d/%m/%Y").date().isoformat()
                    self.assertTrue(bound<=c["as_of"] if field=="effective_from" else bound>c["as_of"])
                for block in ref["blocks"]:
                    self.assertTrue(held["blocks"][ref["document"]+":block:"+str(block)].strip())

    def test_valid_neighbours_survive(self):
        from test.context_suite.test_civil_dependencies import pair
        for rule,a,b in [
            ("SD-01","Bên mua phải đặt cọc.","Đặt cọc là việc giao tài sản."),
            ("SD-09","Thế chấp có hiệu lực kể từ khi đăng ký.","Thời điểm đăng ký là thời điểm ghi vào sổ."),
            ("SD-12","Bên mua phải đăng ký.","Quy chế này quy định cơ chế phối hợp đăng ký trên địa bàn tỉnh."),
            ("SD-12","Bên mua phải đăng ký.","Phạm vi áp dụng cho việc đăng ký trên địa bàn tỉnh.")]:
            self.assertIn(rule,[m["rule"] for m in pair(a,b)["matches"]])


def compare(output):
    """Replay the three new exclusions disabled/enabled without mutating the fixtures."""
    import csv
    from contextlib import nullcontext
    from unittest.mock import patch
    import backend.app.context.civil_scope as scope
    output.mkdir(exist_ok=True,parents=True)
    held=read("civil_sd_holdout")
    runs=[]
    for ctx in (patch.object(scope,"scope_signal",return_value=None),nullcontext()):
        with ctx:
            runs.append((list(regression()),list(holdout())))

    def verdict(item,side="forward"):
        return ", ".join(item[side]["rules"]) or "—"

    def details(ref):
        meta=held["documents"][ref["document"]]
        quote="\n".join(held["blocks"][ref["document"]+":block:"+str(n)] for n in ref["blocks"])
        return [meta["number"],ref["locator"],quote,meta["url"]]

    with (output/"holdout-12.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["Nhóm","Ngày xét","Lý do gán nhãn","Trước A→B","Sau A→B","Sau B→A",
                         "Trước A→C","Sau A→C","Lý do bỏ sót A→B","Phân tích"]+
                        [side+" "+col for side in "ABC" for col in ["Số hiệu","Vị trí","Nội dung","Link"]])
        for c,old,new in zip(held["cases"],runs[0][1],runs[1][1],strict=True):
            parts=[endpoints(held,c[k]) for k in ("source","basis")]
            codes=[{t["normalized"] for a in side for t in a["concepts"]} for side in parts]
            reason=("Không tách được mệnh đề ở ít nhất một phía" if not all(parts)
                    else "Không tìm thấy mã khái niệm chung" if not codes[0] & codes[1]
                    else "Có khái niệm chung, chưa khớp dấu hiệu hai phía")
            writer.writerow([c["rule"],c["as_of"],c["scope"],verdict(old),verdict(new),
                             verdict(new,"reverse"),verdict(old,"negative"),verdict(new,"negative"),
                             ", ".join(new["forward"]["reasons"]),reason if c["rule"] not in new["forward"]["rules"] else ""]
                            +[v for k in ("source","basis","contrast") for v in details(c[k])])

    with (output/"review-14.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["Ca","Trước","Sau","Chiều ngược sau","Nhãn","Lý do đọc tay","Lý do máy","ID A","ID B","A","B"])
        for c,old,new in zip(read("civil_sd_14"),runs[0][0],runs[1][0],strict=True):
            writer.writerow([c["case"],verdict(old),verdict(new),verdict(new,"reverse"),
                             "Loại",c["note"],", ".join(new["forward"]["reasons"]),
                             c["source"]["id"],c["basis"]["id"],c["source"]["quote"],c["basis"]["quote"]])
    for name,(sample,results) in zip(("before","after"),runs):
        print(name,dict(false_candidates_14=sum(bool(r["forward"]["rules"]) for r in sample),
                        correct_group_12=sum(r["rule"] in r["forward"]["rules"] for r in results),
                        contrast_hits_12=sum(bool(r["negative"]["rules"]) for r in results),
                        reverse_hits_12=sum(bool(r["reverse"]["rules"]) for r in results)))


if __name__ == "__main__":
    compare(Path("runtime/sd-review-14"))
