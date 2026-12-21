"""Directional SD rules for candidate pairs. Never promote lexical matches to edges."""
from datetime import datetime
import re

from .civil_scope import annotate, conflict
from .civil_atoms import ACTORS, ACTIONS, evidence, _outside_quotes

# Dependent provision first, controlling provision second. Each signal needs a source span.
SIGNALS = {
    "SD-01": ("definition", r"áp dụng|đối với|phải|có quyền", r"được hiểu là|được định nghĩa là|là việc|là sự"),
    "SD-02": ("subject", r"có quyền|phải|được phép", r"được coi là|đủ tư cách|được xác định là"),
    "SD-03": ("object", r"được phép|phải|được dùng|không được", r"bao gồm|gồm các loại|được phân loại"),
    "SD-04": ("condition", r"nếu|khi đáp ứng|khi đủ|với điều kiện", r"điều kiện|phải đáp ứng|đủ điều kiện"),
    "SD-05": ("right_duty", r"có quyền yêu cầu|được quyền yêu cầu", r"phải|có nghĩa vụ|có trách nhiệm"),
    "SD-06": ("deadline", r"quá hạn|chậm trả|chậm thanh toán|hết thời hạn|chậm thực hiện", r"trong vòng|trong thời hạn|thời hạn|chậm nhất|trong"),
    "SD-07": ("amount", r"theo mức|theo tỷ lệ|không (?:được )?vượt quá|căn cứ vào mức|áp dụng mức|mức lãi suất cao nhất", r"lãi suất|mức|hạn mức|tỷ lệ"),
    "SD-08": ("procedure", r"sau khi hoàn thành|hoàn tất|phải thực hiện thủ tục", r"thủ tục|trình tự|hồ sơ"),
    "SD-09": ("event", r"phát sinh|chấm dứt|có hiệu lực kể từ", r"thời điểm|được xác lập|được hoàn thành"),
    "SD-10": ("consequence", r"bồi thường|chịu trách nhiệm|phải trả lãi|bị phạt", r"phải|có nghĩa vụ|không được"),
    "SD-11": ("exception", r"phải|không được|áp dụng|có nghĩa vụ", r"trừ trường hợp|ngoại trừ trường hợp|không áp dụng đối với"),
    "SD-12": ("scope", r"áp dụng|phải|có quyền", r"phạm vi áp dụng|phạm vi điều chỉnh|trên địa bàn|đối tượng áp dụng"),
}
PATTERNS = {k: tuple(re.compile(r"\b(?:" + x + r")\b", re.I) for x in v[1:]) for k,v in SIGNALS.items()}
TIME = {"ngày", "ngày làm việc", "giờ", "tuần", "tháng", "năm"}
ASSETS = {"ESTATE", "LAND_USE", "COLLATERAL", "REAL_ESTATE", "MOVABLE"}
TRANSACTIONS = {"SALE", "LEASE", "LOAN", "ESCROW", "DEPOSIT", "PLEDGE", "MORTGAGE"}
OPPOSITES = {frozenset(x) for x in (("BUYER","SELLER"), ("BORROWER","LENDER"), ("LESSOR","TENANT"))}


def signals(atom):
    text = _outside_quotes(atom["quote"])
    result = [{}, {}]
    if not atom["concepts"]:
        return result
    for rule, patterns in PATTERNS.items():
        for side, pattern in enumerate(patterns):
            m = pattern.search(text)
            if not m:
                continue
            if side == 1 and rule in ("SD-06", "SD-07"):
                if not any((q["unit"]["normalized"] in TIME) == (rule == "SD-06")
                           and q["value"]["start"] >= atom["start"] + m.end()
                           for q in atom["quantities"]):
                    continue
            if side == 0 and rule == "SD-10" and not re.search(r"\b(vi phạm|chậm|không thực hiện|quá hạn)\b", text, re.I):
                continue
            result[side][rule] = evidence(m.group(), atom["start"] + m.start())
    for term in atom["concepts"]:
        if "side" in term:
            result[term["side"]][term["normalized"]] = term
    return result


def date(value):
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value or "", fmt).date()
        except ValueError:
            pass
    return None


def context_issues(left, right):
    issues = set(left["issues"] + right["issues"])
    if left.get("number") and left.get("number") == right.get("number"):
        issues.add("CHECK_SAME_NUMBER")
    if not all(a.get("legal_version_verified") for a in (left, right)):
        issues.add("CHECK_LEGAL_VERSION")
    starts, ends = [], []
    for a in (left, right):
        start, end = date(a.get("effective_from")), date(a.get("effective_to"))
        if not start or (a.get("effective_to") and not end) or (start and end and end <= start):
            issues.add("CHECK_DATES")
        if start:
            starts.append(start)
        if end:
            ends.append(end)
        if "exception" in a["fields"]:
            issues.add("CHECK_EXCEPTION")
        if a["fields"].get("modality", {}).get("normalized") in {"NO_RIGHT","NO_DUTY","PROHIBITION"}:
            issues.add("CHECK_NEGATION")
    if starts and ends and min(ends) <= max(starts):
        issues.add("NO_CONFIRMED_OVERLAP")
    return issues


def assess(dependent, basis):
    """Evaluate one direction. Call again in reverse, even for an accepted pair."""
    a, b = (item if "context" in item else annotate(item) for item in (dependent, basis))
    result = dict(source=a["id"], target=b["id"], versions=[a["version"], b["version"]],
                  status="REJECTED", matches=[], reasons=[], excluded={})
    def reject(reason):
        result["reasons"] = [reason]
        return result

    if a["document_id"] == b["document_id"] or (a["version"] and a["version"] == b["version"]):
        return reject("SAME_DOCUMENT_OR_CONTENT")
    left, right = ({t["normalized"] for t in x["concepts"]} for x in (a, b))
    common = left & right
    if not common:
        return reject("FALSE_TERM_BOUNDARY" if a["discarded_concepts"] or b["discarded_concepts"] else "NO_SHARED_ANCHOR")
    used, defined = signals(a)[0], signals(b)[1]
    issues = context_issues(a, b)
    if not a.get("version") or not b.get("version"):
        issues.add("MISSING_VERSION")
    if left & TRANSACTIONS and right & TRANSACTIONS and not common & TRANSACTIONS:
        issues.add("CHECK_TRANSACTION")
    if left & ACTORS and right & ACTORS and not common & ACTORS:
        issues.add("CHECK_PARTIES")
    for marker in sorted(used.keys() & defined.keys()):
        key = marker.split(":")[0]
        if marker != key:
            specific = used[marker], defined[marker]
            if any(m["rule"] == key for m in result["matches"]):
                continue
            reason = conflict(key, a, b, *specific)
            if reason:
                result["excluded"][key] = reason
                continue
            issues.add("CHECK_ROLE_SCOPE")
            result["matches"].append(dict(rule=key, attribute=SIGNALS[key][0],
                                          anchors=[specific[0]["normalized"]],
                                          dependent=specific[0], basis=specific[1]))
            continue
        anchors = common & ACTORS if key == "SD-02" else {c for c in common - ACTORS if not c.startswith("SD-")}
        if key == "SD-03":
            anchors &= ASSETS
        if key in {"SD-05", "SD-06", "SD-08", "SD-10"}:
            anchors &= ACTIONS
        if key == "SD-02" and not (common - ACTORS):
            continue
        if key in {"SD-05", "SD-06", "SD-10"}:
            # A deadline for filing a compensation claim is not a deadline to pay it.
            action = b["fields"].get("activity", {}).get("normalized")
            if action in ACTIONS:
                anchors &= {action}
            else:
                issues.add("CHECK_OPERATIVE_ACTION")
        if key == "SD-06":
            if "modality" not in b["fields"] and not re.search(r"thời hạn\s+(?:thực hiện\s+)?(?:nghĩa vụ\s+)?(?:thanh toán|trả tiền|đăng ký|giao hàng)", b["quote"], re.I):
                continue
            if any(t["normalized"] in anchors and t["start"] < b["fields"].get("modality",{}).get("end",0)
                   for t in b["concepts"]) and not any(t["normalized"] in anchors and t["start"] >= b["fields"].get("modality",{}).get("end",0) for t in b["concepts"]):
                continue
        if not anchors:
            continue
        reason = conflict(key, a, b, used[key], defined[key])
        if reason:
            result["excluded"][key] = reason
            continue
        if key == "SD-05":
            parties = frozenset(x["fields"].get("actor", {}).get("normalized") for x in (a,b))
            if parties not in OPPOSITES:
                issues.add("CHECK_COUNTERPARTY")
        result["matches"].append(dict(rule=key, attribute=SIGNALS[key][0],
                                      anchors=sorted(anchors), dependent=used[key], basis=defined[key]))
    if not result["matches"]:
        return reject(next(iter(result["excluded"].values()), "NO_SUPPORTED_DIRECTION"))
    result.update(status="NEEDS_REVIEW" if issues else "NEEDS_LLM", reasons=sorted(issues))
    return result
