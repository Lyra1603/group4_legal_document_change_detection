"""Conservative lexical context for screening civil-law dependency candidates."""
import re


def tags(text, patterns):
    return [key for key, pattern in patterns.items() if re.search(pattern, text)]


REGIMES = {
    "STATE_GUARANTEE": "bảo lãnh chính phủ|chính phủ bảo lãnh|phát hành trái phiếu",
    "LAND_SECURITY": "bảo lãnh bằng quyền sử dụng đất|thế chấp quyền sử dụng đất",
    "PUBLIC_DEBT": "trái phiếu chính phủ|bảo lãnh chính phủ",
    "LABOUR": "lao động|tuyển dụng",
    "INHERITANCE": "thừa kế|di sản",
    "NOTARIAL": "công chứng|chứng thực",
    "PROPERTY": "bất động sản|quyền sử dụng đất",
    "MARRIAGE": "vợ chồng|vợ, chồng",
    "LENDING": "lãi suất|cho vay|khoản vay",
    "ENFORCEMENT": "thi hành án",
}
PROCEDURES = {
    "SECURITY_RELEASE": "xoá đăng ký|xóa đăng ký|hoàn thành (?:xong )?nghĩa vụ trả nợ",
    "GUARANTEE_APPLICATION": "hồ sơ (?:đề nghị )?cấp bảo lãnh|phát hành thư bảo lãnh",
    "NOTARY_TRAINING": "tập sự hành nghề",
    "POWER_OF_ATTORNEY": "hợp đồng ủy quyền|giấy ủy quyền",
    "MORTGAGE_FORM": "thủ tục thế chấp|công chứng hợp đồng thế chấp",
    "PUBLIC_NOTICE": "thời hạn niêm yết",
    "CERTIFICATION": "việc chứng thực|thực hiện chứng thực",
    "FILING": "nộp hồ sơ|thủ tục đăng ký",
}
QUANTITIES = {
    "LAND_AREA": "hạn mức giao đất|diện tích đất",
    "SERVICE_FEE": "mức thu phí|giá dịch vụ|thù lao dịch|mức giá thu",
    "GUARANTEE_FEE": "phí bảo lãnh",
    "CAPITAL_RATIO": "tỷ lệ sở hữu|vốn chủ sở hữu theo tỷ lệ",
    "MIN_CAPITAL": "vốn pháp định",
    "INTEREST_RATE": "lãi suất|mức lãi",
    "EXTRACTION_TERM": "thời hạn khai thác",
}
EVENTS = {
    "SECURITY_REGISTRATION": "thời điểm đăng ký|khi đăng ký|hiệu lực của đăng ký",
    "SECURITY_TERMINATION": "chấm dứt thế chấp",
    "PROJECT_TRANSFER": "chuyển nhượng (?:toàn bộ )?dự án|dự án bất động sản",
    "OFFICE_CLOSURE": "chấm dứt hoạt động",
    "DEATH": "bị chết|chết cùng thời điểm",
    "PAYMENT_DELAY": "chậm thanh toán|chậm trả",
    "PAYMENT_COMPLETION": "hoàn thành (?:xong )?nghĩa vụ trả nợ|đầy đủ nghĩa vụ trả nợ",
}


def locality(issuer):
    # Do not infer a territorial conflict from a missing or central issuer.
    match = re.fullmatch(r"(?:ubnd|hđnd|ủy ban nhân dân|hội đồng nhân dân)\s+(?:tỉnh|thành phố|tp\.?)\s+(.+)", issuer.casefold().strip())
    return match[1] if match else None


def annotate(atom, metadata=None):
    """Works on current and previously exported atoms. Never shift evidence offsets."""
    metadata = metadata or {}
    text = atom["quote"].casefold()
    terms, discarded = [], []
    for term in atom["concepts"]:
        start = term["start"] - atom["start"]
        end = term["end"] - atom["start"]
        before, after = text[:start], text[end:]
        false_term = (
            term["normalized"] == "MOVABLE" and re.search(r"\bhoạt\s+$", before)
            and re.match(r"\s+xuất\b", after)
            or term["normalized"] == "RECEIPT" and re.search(r"\bxác\s+$", before)
            or term["normalized"] == "OWNER" and re.search(r"\bvốn\s+$", before)
        )
        (discarded if false_term else terms).append(term)
    fields = {key: value for key,value in atom["fields"].items()
              if not any(value["start"] == t["start"] and value["end"] == t["end"] for t in discarded)}
    role = "PROVISION"
    if re.search(r"^\s*(?:ví dụ|minh họa)\b|\b(?:anh|chị|ông|bà)\s+[a-z]\b", text):
        role = "EXAMPLE"
    elif re.search(r"được hiểu là|được định nghĩa là|là việc|là sự", text):
        role = "DEFINITION"
    elif re.search(r"^\s*(?:\d+[.)]\s*)?(?:trừ trường hợp|ngoại trừ)", text):
        role = "EXCEPTION"
    elif re.search(r"^\s*(?:\d+[.)]\s*)?(?:nghị định|thông tư|luật) này (?:quy định|hướng dẫn)", text):
        role = "SCOPE"
    elif re.search(r"quy định chuyển tiếp|điều khoản chuyển tiếp", text):
        role = "TRANSITION"
    elif re.search(r"^\s*(?:bãi bỏ|hủy bỏ điều|sửa đổi|bổ sung điều)", text):
        role = "AMENDMENT"

    def scopes(pattern):
        return [dict(raw=m.group(),start=atom["start"]+m.start(),end=atom["start"]+m.end())
                for m in re.finditer(pattern, atom["quote"], re.I)]

    context = dict(
        provision_role=role, legal_regime=tags(text, REGIMES),
        transaction_type=tags(text, {"SALE":"mua bán", "LEASE":"cho thuê|hợp đồng thuê",
                                     "MORTGAGE":"thế chấp", "LOAN":"cho vay|khoản vay",
                                     "GUARANTEE":"bảo lãnh", "DEPOSIT":"đặt cọc", "ESCROW":"ký quỹ"}),
        actor_capacity=fields.get("actor",{}).get("normalized"),
        quantity_type=tags(text, QUANTITIES), procedure_type=tags(text, PROCEDURES),
        procedure_stage=tags(text, {"APPLICATION":"gửi|nộp", "APPRAISAL":"thẩm định",
                                    "APPROVAL":"phê duyệt", "ISSUE":"phát hành thư",
                                    "RELEASE":"xoá đăng ký|xóa đăng ký"}),
        trigger_event=tags(text, EVENTS),
        negation_scope=scopes(r"\b(?:không|chưa|chẳng)\b[^,;.]{0,100}"),
        exception_scope=scopes(r"\b(?:trừ trường hợp|ngoại trừ)\b[^;.]{0,160}"),
        jurisdiction=locality(metadata.get("issuer") or ""),
    )
    return {**atom, "fields":fields, "concepts":terms, "context":context,
            "discarded_concepts":atom.get("discarded_concepts",[])+discarded,
            "missing_fields":sorted(set(atom.get("missing_fields",[])) | (atom["fields"].keys()-fields.keys()))}


def scope_signal(key, a, b, dependent, basis):
    """Bind the marker to the thing defined, event triggered, or domain delimited."""
    left, right = a["quote"].casefold(), b["quote"].casefold()
    if key == "SD-01":
        split = basis["start"] - b["start"]
        head = re.sub(r"^\s*(?:\d+|[a-zđ])[.)]\s*", "", right[:split]).strip(' “”:."')
        if not head or len(head.split()) > 20 or re.match(r"^(?:nếu|khi|trường hợp|đối với)\b",head):
            return None
        # A service provider or instrument in the explanation is not the definiendum.
        words = set(re.findall(r"\w+", head)) - set("và là việc các của một cho tại trên theo được với hoặc trong".split())
        if (words and not words.intersection(re.findall(r"\w+", left))
                and not any(t["end"] <= basis["start"] and
                            t["normalized"] in {u["normalized"] for u in a["concepts"]}
                            for t in b["concepts"])):
            return "DEFINITION_BODY_ONLY"
    if key == "SD-09":
        # Start dates of instruments do not supply transaction event dependencies.
        clause = left[:dependent["end"]-a["start"]]
        if re.search(r"\b(?:nghị quyết|nghị định|thông tư|luật|quyết định|quy chế|quy định) này\s+có hiệu lực kể từ$", clause):
            if re.match(r"\s+(?:ngày\s+\d|ngày ký|ngày ban hành)",left[len(clause):]):
                return "INSTRUMENT_EFFECTIVE_DATE"
    if key == "SD-12" and basis["normalized"] == "trên địa bàn":
        # Locative adjuncts in administrative tasks do not delimit applicability.
        part = right[:basis["start"]-b["start"]]
        if b["context"]["provision_role"] == "SCOPE" or re.search(
                r"\b(?:áp dụng|phạm vi|đối tượng áp dụng|quy chế này quy định|quy định này quy định)\b",right):
            return None
        if re.search(r"\b(?:tuyên truyền|phổ biến|phối hợp|đôn đốc|căn cứ danh mục|báo cáo)\b",part):
            return "ADMINISTRATIVE_LOCATION_ONLY"
    return None


def conflict(key, a, b, dependent, basis):
    """Return a reason to suppress this rule only. Unknown context stays reviewable."""
    x,y = a["context"],b["context"]
    left,right = a["quote"].casefold(),b["quote"].casefold()
    if {x["provision_role"],y["provision_role"]} & {"EXAMPLE","AMENDMENT"}:
        return "NON_OPERATIVE_SOURCE"
    reason = scope_signal(key, a, b, dependent, basis)
    if reason:
        return reason
    if (x["jurisdiction"] and y["jurisdiction"] and x["jurisdiction"] != y["jurisdiction"]
            and key in {"SD-06", "SD-07", "SD-12"}
            and y["jurisdiction"] not in left and x["jurisdiction"] not in right):
        return "DISTINCT_LOCAL_SCOPE"
    if key == "SD-03" and re.search(r"\b(?:dư nợ|khoản nợ|chi phí)\b[^.;]{0,55}bao gồm",right):
        return "NOT_ASSET_CLASSIFICATION"
    if key == "SD-04":
        if (re.match(r"\s+có\s*\)",left[dependent["end"]-a["start"]:])
                and not re.search(r"\bnếu\b(?!\s+có\s*\))|khi đáp ứng|khi đủ|với điều kiện",left)):
            return "OPTIONAL_PARENTHESIS"
        if "POWER_OF_ATTORNEY" in y["procedure_type"] and "lựa chọn hình thức giải quyết" in left:
            return "DISTINCT_DOCUMENT_PURPOSE"
    if key == "SD-06":
        if "EXTRACTION_TERM" in y["quantity_type"] and "ký quỹ" in left:
            return "DURATION_NOT_DUE_DATE"
        if "PAYMENT_DELAY" in x["trigger_event"] and "hoàn thiện hồ sơ" in right and "thanh toán" not in right:
            return "FILING_NOT_PAYMENT"
        if "PUBLIC_NOTICE" in x["procedure_type"] and "CERTIFICATION" in y["procedure_type"]:
            return "NOTICE_NOT_CERTIFICATION"
    if key == "SD-07":
        if left[dependent["start"]-a["start"]:].startswith("theo mức độ"):
            return "QUALITATIVE_DEGREE"
        if x["quantity_type"] and y["quantity_type"] and not set(x["quantity_type"]) & set(y["quantity_type"]):
            return "DISTINCT_MEASURES"
    if key == "SD-08" and x["procedure_type"] and y["procedure_type"]:
        # Filing/registration can be steps of a mortgage procedure. Mere tag
        # disjointness is not evidence that the underlying procedures differ.
        incompatible = (("SECURITY_RELEASE","GUARANTEE_APPLICATION"),
                        ("POWER_OF_ATTORNEY","NOTARY_TRAINING"),
                        ("POWER_OF_ATTORNEY","MORTGAGE_FORM"))
        if (not set(x["procedure_type"]) & set(y["procedure_type"])
                and any(first in x["procedure_type"] and second in y["procedure_type"]
                        for first,second in incompatible)):
            return "DISTINCT_PROCEDURES"
    if key == "SD-09":
        prefix = left[:dependent["start"]-a["start"]].rstrip()
        if re.search(r"\b(?:không|chưa|thu nhập|vấn đề|tranh chấp dân sự)$",prefix):
            return "NOT_POSITIVE_LEGAL_TRIGGER"
        if x["trigger_event"] and y["trigger_event"] and not set(x["trigger_event"]) & set(y["trigger_event"]):
            return "DISTINCT_EVENTS"
    if key == "SD-10":
        if "nhập khẩu" in left and "trả chậm" in left and "chịu trách nhiệm tuân thủ" in left:
            return "PAYMENT_METHOD_NOT_BREACH"
        if "trách nhiệm hình sự" in right and "thu lợi bất chính" in right and "phần họ" in left:
            return "PENAL_CALCULATION_NOT_DUTY"
    if key == "SD-11":
        exception = right[basis["start"]-b["start"]:]
        if "luật khác" in exception and "quy định khác" in exception:
            return "UNSPECIFIED_SPECIAL_LAW"
        if "thừa kế thế vị" in exception and "nghĩa vụ" in left and "thế vị" not in left:
            return "SUCCESSION_NOT_DUTY_EXEMPTION"
        if "không thẩm định lại" in exception and "thẩm định" not in left:
            return "EXCEPTION_FOR_APPRAISAL"
    return None
