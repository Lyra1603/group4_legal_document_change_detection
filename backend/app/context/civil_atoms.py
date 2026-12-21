"""Source-bound civil provisions. No network, inferred quotes or graph writes."""
import re
from unicodedata import normalize

from .civil_roles import role_terms
from .civil_scope import annotate
from .civil_semantic_graph import extract_block, _outside_quotes, _MODALITY_CODES


def canonical(text):
    return " ".join(normalize("NFC", text).casefold().split())


VOCAB = {
    "INHERITANCE": ("thừa kế",), "ESTATE": ("di sản",), "WILL": ("di chúc",),
    "HEIR": ("người thừa kế",), "TESTATOR": ("người lập di chúc",),
    "DIVIDE_ESTATE": ("phân chia di sản",), "FILE": ("nộp hồ sơ",),
    "PROPERTY_TRANSFER": ("chuyển nhượng",), "REPAY": ("trả nợ",),
    "LOAN_INTEREST": ("lãi tiền vay",), "LATE_INTEREST": ("lãi chậm trả",),
    "PAYMENT": ("thực hiện nghĩa vụ thanh toán", "thanh toán", "trả tiền"),
    "NOTIFY": ("thông báo",), "DELIVERY": ("giao hàng", "giao vật"),
    "RECEIPT": ("nhận hàng",), "TRANSFER": ("chuyển giao quyền sở hữu",),
    "COMPENSATION": ("bồi thường thiệt hại",), "INTEREST": ("lãi suất", "trả lãi"),
    "DEPOSIT": ("đặt cọc",), "ESCROW": ("ký quỹ",), "PLEDGE": ("cầm cố",),
    "MORTGAGE": ("thế chấp",), "NOTARIZE": ("công chứng",),
    "AUTHENTICATE": ("chứng thực",), "REGISTER": ("đăng ký",),
    "SALE": ("hợp đồng mua bán",), "LOAN": ("hợp đồng vay",),
    "LEASE": ("hợp đồng thuê",), "LAND_USE": ("quyền sử dụng đất",),
    "COLLATERAL": ("tài sản bảo đảm",), "REAL_ESTATE": ("bất động sản",),
    "MOVABLE": ("động sản",), "GUARANTEE": ("bảo lãnh",),
    "BUYER": ("bên mua",), "SELLER": ("bên bán",),
    "LENDER": ("bên cho vay",), "BORROWER": ("bên vay",),
    "LESSOR": ("bên cho thuê",), "TENANT": ("bên thuê",),
    "OWNER": ("chủ sở hữu",), "POSSESSOR": ("người chiếm hữu",),
}
ACTORS = {"HEIR", "TESTATOR", "BUYER", "SELLER", "LENDER", "BORROWER", "LESSOR", "TENANT", "OWNER", "POSSESSOR"}
ACTIONS = {"DIVIDE_ESTATE", "FILE", "PROPERTY_TRANSFER", "REPAY", "PAYMENT", "NOTIFY", "DELIVERY", "RECEIPT", "TRANSFER", "COMPENSATION", "INTEREST",
           "DEPOSIT", "ESCROW", "PLEDGE", "MORTGAGE", "NOTARIZE", "AUTHENTICATE", "REGISTER", "GUARANTEE"}
INDEX = {word: code for code, words in VOCAB.items() for word in words}


def alternatives(words):
    return "|".join(map(re.escape, sorted(words, key=len, reverse=True)))


TERM = re.compile(r"\b(?:" + alternatives(INDEX) + r")\b", re.I)
MOD = re.compile(r"\b(?:" + alternatives(_MODALITY_CODES) + r")\b", re.I)
ACTIONS_RE = alternatives(w for w, code in INDEX.items() if code in ACTIONS)
BREAK = re.compile(r"(?:;\s*|(?<!\d)[.!?]\s+(?=[A-ZĐÀ-ÞẠ-Ỹ])|\s+và\s+(?=(?:" +
                   alternatives(_MODALITY_CODES) + "|" + ACTIONS_RE + r")\b))")
QUANTITY = re.compile(r"(?<![\w/.,])(\d+(?:[.,]\d+)*)\s*(ngày làm việc|ngày|giờ|tháng|năm|tuần|"
                      r"triệu đồng|tỷ đồng|đồng|%/năm|%)(?!\w)", re.I)
EVENT = re.compile(r"\b(?:kể từ|sau khi|từ thời điểm|khi)\s+[^,;.]{1,100}", re.I)
EFFECT = re.compile(r"\b(?:phát sinh|chấm dứt|vô hiệu|chịu trách nhiệm|phải trả lãi|bồi thường thiệt hại)\b", re.I)
EXCLUDED = re.compile(r"^\s*(?:\d+[.)]\s*)?(?:sửa đổi|bổ sung|bãi bỏ|thay thế|hủy bỏ điều)\b", re.I)


def evidence(raw, start, code=None):
    return dict(raw=raw, normalized=code or canonical(raw), start=start, end=start + len(raw))


def atoms(record, node):
    """Use block-relative offsets. Shared actor/modal evidence stays in the parent block."""
    text, base = record["quote"], record["start"]
    if record["document_id"] != node["document_id"] or record["end"] != base + len(text):
        raise ValueError("SOURCE_COORDINATES_MISMATCH")
    visible = _outside_quotes(text)
    visible = re.sub(r"\bvốn chủ sở hữu\b", lambda m: " " * len(m.group()), visible, flags=re.I)
    if EXCLUDED.match(visible) or not visible.strip():
        return
    inherited = {}
    start = 0
    for boundary in [*BREAK.finditer(visible), None]:
        stop = boundary.start() if boundary else len(text)
        if boundary and visible[stop] in ".!?":
            stop += 1
        lo = start + len(text[start:stop]) - len(text[start:stop].lstrip())
        hi = start + len(text[start:stop].rstrip())
        fragment = visible[lo:hi]
        pos = base + lo
        start = boundary.end() if boundary else len(text)
        if not fragment.strip() or EXCLUDED.match(fragment):
            inherited = {}
            continue
        fields = {}
        def span(m, code=None, group=0):
            return evidence(text[lo+m.start(group):lo+m.end(group)], pos+m.start(group), code)
        terms = [span(m, INDEX[canonical(m.group())]) for m in TERM.finditer(fragment)]
        terms.extend(role_terms(text[lo:hi], fragment, pos))
        mods = list(MOD.finditer(fragment))
        issues = []
        if len(mods) > 1:
            issues.append("MULTIPLE_MODALITIES")
        values = (record["values"] if lo == 0 and hi == len(text)
                  else extract_block(text[lo:hi], pos))
        for key, val in values.items():
            if val.get("status") == "FOUND":
                a, b = val["start"], val["end"]
                if pos <= a < b <= base+hi and visible[a-base:b-base].strip():
                    fields[key] = evidence(text[a-base:b-base], a)
        if len(mods) == 1:
            fields["modality"] = span(mods[0], _MODALITY_CODES[canonical(mods[0].group())])
        actors = [t for t in terms if t["normalized"] in ACTORS]
        subjects = [a for a in actors if mods and a["end"] <= pos + mods[0].start()]
        if subjects and len(mods) == 1:
            fields["actor"] = subjects[-1]
            if len(subjects) > 1:
                issues.append("CHECK_ACTOR")
        for key in ("actor", "activity", "object"):
            if key in fields:
                item = fields[key]
                item["normalized"] = INDEX.get(canonical(item["raw"]), canonical(item["raw"]))
        if inherited and actors and actors[0]["start"] == pos:
            inherited = {}
        if inherited:
            for key, item in inherited.items():
                if key == "actor" or key not in fields:
                    fields[key] = dict(item, inherited=True)
            issues.append("CHECK_SHARED_SCOPE")
        for item in terms:
            code = item["normalized"]
            if code in ACTIONS and item["start"] >= fields.get("modality", {}).get("end", pos):
                fields["activity"] = item
                break
        if len(mods) > 1:
            fields.pop("activity", None)
        if "modality" in fields and "activity" in fields and fields["activity"]["start"] < fields["modality"]["end"]:
            issues.append("CHECK_ACTION_SCOPE")
        for actor in actors:
            if actor["start"] >= fields.get("activity", {}).get("end", base+hi):
                fields["counterparty_candidate"] = actor
                break
        for key, pattern in (("legal_event", EVENT), ("legal_consequence", EFFECT)):
            match = pattern.search(fragment)
            if match:
                fields[key] = span(match)
        quantities = [dict(value=span(m, group=1), unit=span(m, group=2)) for m in QUANTITY.finditer(fragment)]
        inherited = {}
        if boundary and boundary.group().strip() == "và" and len(mods) <= 1:
            inherited = {k: fields[k] for k in ("actor","modality") if k in fields}
        scope = record.get("extraction_scope", "ARTICLES")
        if scope != "ARTICLES" or not record.get("article"):
            issues.append("CHECK_STRUCTURE")
        if node.get("identity_review") or node.get("metadata_status") != "MATCHED":
            issues.append("CHECK_IDENTITY")
        if node.get("parser_status") != "SUCCESS":
            issues.append("CHECK_PARSER")
        if any(c in text[lo:hi] for c in '“”"'):
            issues.append("CHECK_QUOTATION")
        if any(k in fields for k in ("exception", "condition")) and boundary and inherited:
            issues.append("CHECK_SHARED_CONDITION")
        if not fields and not terms and not quantities and not record.get("semantic_labels"):
            continue
        missing = sorted({"actor","activity","object","modality","right_or_duty","condition",
                          "exception","legal_event","legal_consequence","temporal_scope","territory",
                          "counterparty_candidate"} - fields.keys())
        yield annotate(dict(missing_fields=missing, id=f"{node['document_id']}:{record['source_ref']}:{pos}:{base+hi}",
                   document_id=node["document_id"], version=node["version_sha256"],
                   source_ref=record["source_ref"], article=record.get("article"),
                   clause=record.get("clause"), point=record.get("point"), scope=scope,
                   start=pos, end=base+hi, quote=text[lo:hi], parent_id=record["id"],
                   fields=fields, concepts=terms, quantities=quantities, issues=issues,
                   extraction_method="CIVIL_RULES_V2", validation_status="UNVERIFIED",
                   confidence=None), node)
