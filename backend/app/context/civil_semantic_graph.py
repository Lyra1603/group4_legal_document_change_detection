"""Extract source-bound phrases and link reviewed civil-law provision patterns."""

from collections import defaultdict
from datetime import date, datetime
from functools import cache
import re

# Patterns capture only phrases present in the source. Absent values stay unknown.
ACTORS = (
    r"cơ quan đăng ký|văn phòng đăng ký đất đai|trung tâm đăng ký(?: giao dịch, tài sản)?|"
    r"chấp hành viên|người yêu cầu(?: đăng ký)?|bên nhận (?:bảo đảm|thế chấp|cầm cố)|"
    r"bên (?:bảo đảm|thế chấp|cầm cố)|chủ đầu tư|người thứ ba|người phải thi hành án|"
    r"tổ chức, cá nhân|cá nhân, pháp nhân|chủ sở hữu|người sử dụng đất|"
    r"ủy ban nhân dân(?: cấp (?:tỉnh|huyện|xã))?|hội đồng nhân dân|tòa án(?: nhân dân)?|"
    r"cơ quan thi hành án dân sự|người được thi hành án|người có quyền lợi, nghĩa vụ liên quan|"
    r"người lao động|người sử dụng lao động|người tiêu dùng|bên mua|bên bán|"
    r"bên thuê|bên cho thuê|người thừa kế|người để lại di sản|người đại diện|"
    r"hộ gia đình|doanh nghiệp|hợp tác xã|cá nhân"
)
OBJECTS = (
    r"quyền sử dụng đất|tài sản gắn liền với đất(?: hình thành trong tương lai)?|"
    r"hợp đồng (?:bảo đảm|thế chấp)|biện pháp bảo đảm|tài sản (?:bảo đảm|thế chấp|ký quỹ)|"
    r"hồ sơ(?: đăng ký)?|phiếu yêu cầu(?: đăng ký)?|quyền tài sản|"
    r"nghĩa vụ được bảo đảm|tàu bay|tàu biển|động sản|bất động sản|"
    r"di sản|nhà ở|hợp đồng mua bán|hợp đồng thuê|hợp đồng lao động|"
    r"quyền sở hữu tài sản|quyền sở hữu công nghiệp|quyền sở hữu|quyền tác giả|tiền bồi thường|quốc tịch|tài sản gửi giữ|tài sản"
)
PATTERNS = {
    "actor": rf"(?:{ACTORS})\b",
    "object": rf"(?:{OBJECTS})\b",
    "activity": (
        r"(?:đăng ký (?:thay đổi|thế chấp|biện pháp bảo đảm)|xóa đăng ký|hủy đăng ký|"
        r"nộp hồ sơ|xử lý tài sản bảo đảm|gửi vào tài khoản phong tỏa|"
        r"cập nhật nội dung đăng ký|giao tài sản|cung cấp thông tin|nắm giữ tài sản bảo đảm|"
        r"chuyển nhượng|bồi thường thiệt hại|giao kết hợp đồng|thực hiện hợp đồng|"
        r"chấm dứt hợp đồng|phân chia di sản|khai nhận di sản|đăng ký quyền sở hữu|"
        r"chuyển quyền sở hữu tài sản|khai sinh và khai tử|đòi lại tài sản|có quốc tịch)\b"
    ),
    "modality": r"(?:không có quyền|không phải|không được|nghiêm cấm|bị cấm|phải|được quyền|có quyền|có nghĩa vụ|có trách nhiệm)\b",
    "right_or_duty": (
        r"(?:không có quyền|không phải|không được|nghiêm cấm|bị cấm|phải|được quyền|có quyền|có nghĩa vụ|có trách nhiệm)\s+"
        r"(?:(?!\s+trừ\b|,\s*(?:nếu|trừ)\b)[^;.!?\n])+"
    ),
    "condition": r"(?:trong trường hợp|trường hợp|nếu)\s+(?:(?!\s+thì\b|,\s*trừ\b)[^;.!?\n])+",
    "exception": r"(?:trừ trường hợp|ngoại trừ|trừ khi)[^;.!?\n]+",
    "territory": r"(?:trên phạm vi cả nước|trên địa bàn [^,;.!?\n]+|trên lãnh thổ Việt Nam)",
    "temporal_scope": (
        r"(?:sau (?:[0-9]+\s+(?:ngày|tháng|năm)|thời điểm)|kể từ (?:ngày|thời điểm)|từ thời điểm|trong thời hạn|có hiệu lực từ ngày)"
        r"[^,;.!?\n]+"
    ),
}
# Literal cues retain offsets and are candidate attributes, not legal conclusions.
PATTERNS.update({
    "rights": r"(?:có quyền|được quyền)\s+[^;.!?\n]+",
    "obligations": r"(?:có nghĩa vụ|có trách nhiệm|phải)\s+[^;.!?\n]+",
    "prohibitions": r"(?:nghiêm cấm|bị cấm|không được)\s+[^;.!?\n]+",
    "definitions": r"(?:được hiểu là|được định nghĩa là|sau đây gọi là)\s+(?!(?:nội dung\s+)?(?:sau đây|như sau)\b)[^\s;.!?\n][^;.!?\n]*",
    "procedures": r"(?:trình tự|thủ tục|hồ sơ gồm|nộp hồ sơ)\b[^;.!?\n]*",
    "authority": r"(?:cơ quan có thẩm quyền|thẩm quyền thuộc về|có thẩm quyền)\b[^;.!?\n]*",
    "quantitative_constraints": r"\d+(?:[.,]\d+)*\s*(?:%|đồng\b|triệu đồng\b|tỷ đồng\b)",
    "legal_consequences": r"(?:bị hủy bỏ|phải bồi thường|bị vô hiệu|phải hoàn trả)\b[^;.!?\n]*",
    "legal_events": r"(?:kể từ khi|kể từ ngày|từ thời điểm|sau khi)\s+[^,;.!?\n]+",
})
PATTERNS = {name: re.compile(r"\b" + pattern, re.IGNORECASE) for name, pattern in PATTERNS.items()}
# Roles require a proposition about the event and its consequence in the same source span.
_THIRD_PARTY_EFFECT = r"hiệu lực đối kháng với người thứ ba"
_REGISTRATION_AT_AUTHORITY = (
    r"\bthời điểm đăng ký tại cơ quan có thẩm quyền"
    r"(?: theo quy định của pháp luật(?: liên quan)?)? là thời điểm "
    rf"biện pháp bảo đảm phát sinh {_THIRD_PARTY_EFFECT}\b"
)
_REGISTRATION_MOMENT_END = r"thời điểm đăng ký(?: biện pháp bảo đảm| thế chấp)?(?=\s*(?:[.;]|$))"
ROLE_PATTERNS = {
    "sets_registration_time": re.compile(
        r"\bthời điểm có hiệu lực của (?:việc )?đăng ký(?: thế chấp| biện pháp bảo đảm)? "
        r"đối với quyền sử dụng đất(?:, tài sản gắn liền với đất| và tài sản gắn liền với đất)? "
        r"là thời điểm (?:cơ quan đăng ký|văn phòng đăng ký đất đai) "
        r"(?:ghi(?:, | hoặc ))?(?:ghi|cập nhật) nội dung đăng ký vào (?:Sổ địa chính|Cơ sở dữ liệu)\b",
        re.I,
    ),
    "sets_change_registration_time": re.compile(
        r"\btrường hợp bổ sung tài sản thế chấp là quyền sử dụng đất\b[^.;]{0,160}?"
        r"\bthì thời điểm có hiệu lực của (?:việc )?đăng ký được xác định là thời điểm "
        r"(?:cơ quan đăng ký|văn phòng đăng ký đất đai) ghi nội dung đăng ký thay đổi vào Sổ địa chính\b",
        re.I,
    ),
    "sets_legacy_registration_time": re.compile(
        r"\btrường hợp tài sản bảo đảm là quyền sử dụng đất\b[^.;]{0,150}?"
        r"\bthì thời điểm đăng ký giao dịch bảo đảm là thời điểm cơ quan đăng ký nhận hồ sơ đăng ký hợp lệ\b",
        re.I,
    ),
    "uses_registration_time": re.compile(
        rf"{_REGISTRATION_AT_AUTHORITY}|"
        rf"\bthế chấp (?:tài sản|quyền sử dụng đất) phát sinh {_THIRD_PARTY_EFFECT} "
        rf"kể từ {_REGISTRATION_MOMENT_END}|"
        rf"\btrường hợp được đăng ký thì biện pháp bảo đảm phát sinh {_THIRD_PARTY_EFFECT}"
        rf" kể từ {_REGISTRATION_MOMENT_END}",
        re.I,
    ),
    "uses_registration_time_alternative": re.compile(
        rf"^\s*(?:\d+[.)]\s*)?(?P<registration>biện pháp bảo đảm phát sinh {_THIRD_PARTY_EFFECT}"
        r" từ khi đăng ký biện pháp bảo đảm)(?= hoặc bên nhận bảo đảm nắm giữ hoặc chiếm giữ "
        r"tài sản bảo đảm\s*[.]?\s*$)",
        re.I,
    ),
    "uses_escrow_time": re.compile(
        r"\bhiệu lực đối kháng[^.;]{0,95}?tài sản ký quỹ được gửi vào tài khoản phong tỏa\b", re.I),
    "uses_possession_time": re.compile(
        rf"\b{_THIRD_PARTY_EFFECT}[^.;]{{0,100}}?(?:kể từ|từ) thời điểm [^,.;]{{0,80}}?"
        r"\b(?:nắm giữ|chiếm giữ) tài sản\b",
        re.I,
    ),
    "uses_uncertain_registration_time": re.compile(
        rf"\bbiện pháp bảo đảm phát sinh {_THIRD_PARTY_EFFECT} từ khi đăng ký biện pháp bảo đảm "
        r"hoặc bên nhận bảo đảm nắm giữ hoặc chiếm giữ tài sản bảo đảm\b|"
        rf"\b(?:cầm cố bất động sản có|bảo lưu quyền sở hữu phát sinh) {_THIRD_PARTY_EFFECT}"
        r" kể từ thời điểm đăng ký\b",
        re.I,
    ),
    "uses_legacy_registration_time": re.compile(
        r"\bgiao dịch bảo đảm(?: đó)? có giá trị pháp lý đối với người thứ ba,?"
        r" kể từ thời điểm đăng ký\b", re.I),
    "contract_effective": re.compile(
        rf"\bbiện pháp bảo đảm chỉ phát sinh {_THIRD_PARTY_EFFECT} "
        r"trong trường hợp hợp đồng bảo đảm đã có hiệu lực pháp luật\b", re.I),
}
_AUTHORITY_PATTERN = re.compile(_REGISTRATION_AT_AUTHORITY, re.I)
_ROLE_NEGATION = re.compile(r"\b(?:không|chưa)(?:\s+(?:phải(?:\s+là)?|được))?\s+$", re.I)
_INLINE_QUOTE = re.compile(r'“[^”]*(?:”|$)|"[^"]*(?:"|$)')
_MODERN_TARGET_ROLES = (
    "uses_registration_time", "uses_registration_time_alternative", "uses_escrow_time", "uses_possession_time",
    "uses_uncertain_registration_time",
)
_TARGET_ROLES_BY_SOURCE = {
    "sets_registration_time": _MODERN_TARGET_ROLES,
    "sets_change_registration_time": _MODERN_TARGET_ROLES,
    "sets_legacy_registration_time": ("uses_legacy_registration_time",),
}
RULE_ID = "LAND_SECURITY_REGISTRATION_TIME"
# The rule is only grounded one way: the provision that sets the moment can change
# how the provision that uses it applies, not the other way round.
_EVENT_SETTING_ROLES = frozenset(_TARGET_ROLES_BY_SOURCE)


def sets_registration_event(code):
    return code in _EVENT_SETTING_ROLES
NEGATED_PREFIX = re.compile(r"\bkhông\s+$", re.I)

# These labels describe explicit wording. The relation rule verifies the roles separately.
SEMANTIC_RULES = {
    "DUTY": ("Quy định nghĩa vụ", r"\b(?:phải|có nghĩa vụ|có trách nhiệm)\b"),
    "RIGHT": ("Quy định quyền", r"\b(?:có quyền|được quyền)\b"),
    "PROHIBITION": ("Quy định cấm", r"\b(?:không được|nghiêm cấm|bị cấm)\b"),
    "CONDITION": ("Điều kiện áp dụng", PATTERNS["condition"].pattern),
    "EXCEPTION": ("Ngoại lệ", PATTERNS["exception"].pattern),
    "DEFINITION": ("Giải thích khái niệm", r"\b(?:được hiểu là|được định nghĩa là|được gọi là)\b"),
    "PROCEDURE": ("Đề cập trình tự, thủ tục", r"\b(?:trình tự|thủ tục)\b"),
    "TEMPORAL_SCOPE": ("Mốc hoặc thời hạn áp dụng", PATTERNS["temporal_scope"].pattern),
    "TERRITORIAL_SCOPE": ("Phạm vi địa bàn", PATTERNS["territory"].pattern),
}
ROLE_LABELS = {
    "sets_registration_time": "Xác định mốc đăng ký",
    "sets_change_registration_time": "Xác định mốc đăng ký thay đổi tài sản thế chấp",
    "sets_legacy_registration_time": "Xác định mốc đăng ký giao dịch bảo đảm theo bản chụp cũ",
    "uses_registration_time": "Sử dụng mốc đăng ký",
    "uses_registration_time_alternative": "Sử dụng mốc đăng ký trong một nhánh áp dụng",
    "uses_escrow_time": "Sử dụng mốc gửi tài sản ký quỹ",
    "uses_possession_time": "Sử dụng mốc nắm giữ hoặc chiếm giữ tài sản",
    "uses_uncertain_registration_time": "Có mốc đăng ký, cần làm rõ phạm vi",
    "uses_legacy_registration_time": "Sử dụng mốc đăng ký giao dịch bảo đảm theo bản chụp cũ",
    "contract_effective": "Điều kiện hiệu lực hợp đồng bảo đảm",
}


_BRANCH_START = r"(?:trong trường hợp|trường hợp|nếu|sau khi)\b"
_BRANCH_BREAK = re.compile(rf"[;.!?]\s+(?={_BRANCH_START})", re.I)
_SENTENCE_BREAK = re.compile(r"(?<=\w{3})[.!?]\s+(?=\w)")
_CONDITION_END = re.compile(r"\s+thì\s+", re.I)
_PROCEDURAL_ACTION = re.compile(r"\b(?:thực hiện|tiến hành)\s+((?:xóa|hủy|đăng ký)\b[^.!?;]+)", re.I)
_LEADING_LABEL = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]|[a-zđ]\))\s+", re.I)
_EMBEDDED_RIGHT = re.compile(r"\b(?:bên|người|chủ thể)(?: đang)?\s+$", re.I)
_COORDINATED_ACTOR = re.compile(
    rf"\b(?:{ACTORS})(?: tài sản)?(?: và (?:bên|người|chủ thể) có quyền [^.;,]{{1,100}})$", re.I)
_MODALITY_CODES = {
    "không phải": "NO_DUTY", "không có quyền": "NO_RIGHT", "không được": "PROHIBITION",
    "bị cấm": "PROHIBITION", "nghiêm cấm": "PROHIBITION", "có quyền": "RIGHT", "được quyền": "RIGHT",
    "phải": "DUTY", "có nghĩa vụ": "DUTY", "có trách nhiệm": "DUTY",
}
_MODALITY_LABELS = {
    "NO_DUTY": "Miễn nghĩa vụ", "NO_RIGHT": "Phủ định quyền",
    **{key: SEMANTIC_RULES[key][0] for key in ("PROHIBITION", "RIGHT", "DUTY")},
}


def _outside_quotes(text):
    return _INLINE_QUOTE.sub(lambda match: " " * len(match.group()), text)


def provision_fragments(text, offset=0):
    """Split explicit conditional branches and preserve original block offsets."""
    start = 0
    visible = _outside_quotes(text)
    boundaries = {match.start(): match for match in _SENTENCE_BREAK.finditer(visible)
                  if visible[match.end()].isupper()}
    boundaries.update({match.start(): match for match in _BRANCH_BREAK.finditer(visible)})
    for _, boundary in sorted(boundaries.items()):
        end = boundary.start() + int(text[boundary.start()] != ";")
        yield text[start:end], offset + start, offset + end
        start = boundary.end()
    yield text[start:], offset + start, offset + len(text)


def _predicate(text):
    visible = _outside_quotes(text)
    label = _LEADING_LABEL.match(visible)
    start = label.end() if label else 0
    exception = PATTERNS["exception"].search(visible, start)
    stop = exception.start() if exception else len(visible)
    separator = _CONDITION_END.search(visible, start, stop)
    predicate_start = separator.end() if separator else start
    actors = list(PATTERNS["actor"].finditer(visible, predicate_start, stop))
    matches = [match for match in PATTERNS["modality"].finditer(visible, predicate_start, stop)
               if not any(actor.start() <= match.start() < actor.end() for actor in actors)]
    while len(matches) > 1 and matches[0].group().lower() == "có quyền" and _EMBEDDED_RIGHT.search(
            visible, predicate_start, matches[0].start()):
        matches.pop(0)
    return visible, start, separator, matches, stop


def classify_provision(text, offset=0):
    labels = []
    visible, _, separator, modalities, stop = _predicate(text)
    if modalities:
        modal = modalities[0]
        code = _MODALITY_CODES[modal.group().lower()]
        label = _MODALITY_LABELS[code]
        if len(modalities) > 1 and not _EMBEDDED_RIGHT.search(visible, 0, modalities[1].start()):
            code, label = "NEEDS_REVIEW", "Cần phân định các mệnh đề"
        labels.append(dict(code=code, label=label, **_span(modal, offset)))
    procedure = _PROCEDURAL_ACTION.search(visible, separator.end() if separator else 0, stop)
    if procedure and not modalities:
        labels.append(dict(code="PROCEDURE", label=SEMANTIC_RULES["PROCEDURE"][0], **_span(procedure, offset)))
    for code, (label, pattern) in SEMANTIC_RULES.items():
        if code in {"DUTY", "RIGHT", "PROHIBITION"} or (code == "PROCEDURE" and procedure and not modalities):
            continue
        for match in re.finditer(pattern, visible, re.I):
            if code == "DEFINITION" and NEGATED_PREFIX.search(visible, 0, match.start()):
                continue
            if code == "CONDITION" and re.search(r"\btrừ\s+$", visible[:match.start()], re.I):
                continue
            labels.append(dict(code=code, label=label, **_span(match, offset, text)))
            break
    return labels


def _value(text, start, end, offset):
    return dict(value=text[start:end], start=offset + start, end=offset + end, status="FOUND")


def _span(match, offset=0, original=None):
    if not match:
        return {"value": None, "status": "NOT_FOUND"}
    text = original if original is not None else match.string
    return _value(text, match.start(), match.end(), offset)


def extract_block(text, offset=0):
    visible, start, separator, modalities, stop = _predicate(text)
    modal = modalities[0] if modalities else None
    attrs = {name: _span(pattern.search(visible, start), offset, text) for name, pattern in PATTERNS.items()}
    if separator:
        attrs["condition"] = _value(text, start, separator.start(), offset)
    elif attrs["condition"].get("start", offset + stop) >= offset + stop:
        attrs["condition"] = _span(None)
    attrs["modality"] = _span(modal, offset)
    attrs["right_or_duty"] = _span(None)

    if separator:
        time = attrs["temporal_scope"]
        if time.get("start", offset + stop) < offset + separator.start() < time["end"]:
            attrs["temporal_scope"] = _value(text, time["start"] - offset, separator.start(), offset)

    if modal:
        subject_start = separator.end() if separator else start
        subject = visible[subject_start:modal.start()].rstrip()
        coordinated = _COORDINATED_ACTOR.search(subject)
        if coordinated:
            attrs["actor"] = _value(text, subject_start + coordinated.start(),
                                    subject_start + coordinated.end(), offset)
        else:
            actor = PATTERNS["actor"].search(visible, subject_start, modal.start())
            attrs["actor"] = _span(actor, offset, text)
        duty = PATTERNS["right_or_duty"].match(visible, modal.start(), stop)
        if duty:
            end = len(text[:duty.end()].rstrip(" ,"))
            attrs["right_or_duty"] = _value(text, duty.start(), end, offset)
        timing_only = separator and re.match(r"\s+(?:trước|sau)\b", visible[modal.end():], re.I)
        for name in ("object", "activity", "temporal_scope", "territory"):
            after = (PATTERNS[name].search(visible, start, separator.start())
                     if timing_only and name in {"object", "activity"}
                     else PATTERNS[name].search(visible, modal.end(), stop))
            if after:
                attrs[name] = _span(after, offset, text)
            elif attrs[name].get("start", offset + stop) >= offset + stop:
                attrs[name] = _span(None)
        if len(modalities) > 1 and not _EMBEDDED_RIGHT.search(visible, 0, modalities[1].start()):
            for name in ("actor", "modality", "right_or_duty", "object", "activity", "temporal_scope", "territory"):
                attrs[name] = {"value": None, "status": "INSUFFICIENT_EVIDENCE",
                               "reason": "MULTIPLE_UNRESOLVED_PREDICATES"}
    elif procedure := _PROCEDURAL_ACTION.search(visible, separator.end() if separator else start, stop):
        attrs["activity"] = _value(text, procedure.start(1), procedure.end(1), offset)
        attrs["right_or_duty"] = _span(procedure, offset, text)
        attrs["object"] = _span(PATTERNS["object"].search(visible, procedure.start(1), procedure.end(1)), offset, text)
    # Negations and exemptions must not become affirmative duties or rights.
    for field in ('rights', 'obligations'):
        span = attrs[field]
        if span.get('value') and re.search(r'\b(?:không|chưa|miễn)\s+$',
                                            text[:span['start'] - offset], re.I):
            attrs[field] = _span(None)
    return attrs


def _find_registration_role(text):
    quoted = [(span.start(), span.end()) for span in _INLINE_QUOTE.finditer(text)]
    for role, pattern in ROLE_PATTERNS.items():
        for match in pattern.finditer(text):
            if _ROLE_NEGATION.search(text, 0, match.start()):
                continue
            if any(match.start() < end and start < match.end() for start, end in quoted):
                continue
            return role, match
    return None


def _registration_span(match, offset=0):
    # For a verified alternative, only the registration branch participates in the edge.
    group = "registration" if "registration" in match.groupdict() else 0
    return _value(match.string, match.start(group), match.end(group), offset)


def extract_attributes(tree, document_id, number=None):
    """Use the parser's source spans and skip headings, quotes, and unsupported blocks."""
    blocks = {block["source_ref"]: block for block in tree["source_blocks"]}

    def walk(node, article=None, clause=None, point=None):
        if node["kind"] == "QUOTATION":
            return
        if node["kind"] == "ARTICLE":
            article = node["label"]
        elif node["kind"] == "CLAUSE":
            clause = node["label"]
        elif node["kind"] == "POINT":
            point = node["label"]
        for i, segment in enumerate(node["segments"]):
            if i == 0 and node["kind"] == "ARTICLE" and node.get("heading"):
                continue
            block = blocks[segment["source_ref"]]
            if block["kind"] != "PARAGRAPH":
                continue
            start, end = segment["start"], segment["end"]
            quote = block["text"][start:end]
            fragments = list(provision_fragments(quote, start))
            role = _find_registration_role(quote) if number else None
            if role and len(fragments) > 1:
                # Semantic evidence refers to the parser's original provision.
                fragments.append((quote, start, end))
            for wording, lower, upper in fragments:
                role_only = role and len(fragments) > 1 and (lower, upper) == (start, end)
                attrs = {} if role_only else extract_block(wording, lower)
                labels = [] if role_only else classify_provision(wording, lower)
                if role and (lower, upper) == (start, end):
                    code, match = role
                    span = _registration_span(match, start)
                    attrs["semantic_role"] = {**span, "code": code}
                    labels.append(dict(code=code, label=ROLE_LABELS[code], **span))
                if labels or any(value["status"] == "FOUND" for value in attrs.values()):
                    yield {
                        "id": f"{document_id}:{segment['source_ref']}:{lower}:{upper}",
                        "document_id": document_id, "article": article, "clause": clause, "point": point,
                        "source_ref": segment["source_ref"], "start": lower, "end": upper,
                        "quote": wording, "values": attrs, "semantic_labels": labels,
                    }
        for child in node["children"]:
            yield from walk(child, article, clause, point)

    for article in tree["articles"]:
        yield from walk(article)


def _status_for_rule(source_role, target_role, source, target, conditions):
    if source_role == "sets_legacy_registration_time":
        return ("NEEDS_REVIEW", "Hai quy định dùng thuật ngữ giao dịch bảo đảm. Cần xác minh "
                "phiên bản và thời gian áp dụng của hai bản chụp trước khi xác nhận.")
    if target_role == "uses_escrow_time":
        return ("REJECTED", "Khoản về ký quỹ dùng mốc gửi tài sản vào tài khoản phong tỏa, "
                "khác mốc đăng ký quyền sử dụng đất.")
    if target_role == "uses_possession_time":
        return ("REJECTED", "Quy định đích dùng mốc nắm giữ hoặc chiếm giữ tài sản.")
    if source_role == "sets_change_registration_time":
        return ("NEEDS_REVIEW", "Nguồn chỉ đặt mốc khi bổ sung tài sản thế chấp. Cần đối chiếu "
                "loại đăng ký, phạm vi và phiên bản áp dụng ở đích.")
    if target_role == "uses_uncertain_registration_time":
        return ("NEEDS_REVIEW", "Quy định đích có thêm sự kiện, loại biện pháp hoặc điều kiện. "
                "Cần làm rõ phạm vi áp dụng đối với quyền sử dụng đất.")
    for endpoint in (source, target):
        exception = endpoint["values"].get("exception") or {}
        trigger = endpoint["values"]["semantic_role"]
        if (exception.get("status") == "FOUND"
                and exception["start"] < trigger["end"] and trigger["start"] < exception["end"]):
            return ("NEEDS_REVIEW", "Mốc xuất hiện trong ngoại lệ. Cần xác định quy định mà ngoại lệ giới hạn.")
    if target_role != "uses_registration_time_alternative" and any(
            ROLE_PATTERNS[role].search(target["quote"]) for role in ("uses_escrow_time", "uses_possession_time")):
        return ("NEEDS_REVIEW", "Đoạn đích nêu nhiều sự kiện. Cần xác định nhánh dùng mốc đăng ký.")
    if target["point"] is not None:
        return ("NEEDS_REVIEW", "Quy định đích nằm ở cấp Điểm. Cần đối chiếu phạm vi từ Khoản hoặc Điều cha.")
    if _AUTHORITY_PATTERN.fullmatch(target["values"]["semantic_role"]["value"]) and not conditions:
        return ("NEEDS_REVIEW", "Thiếu căn cứ về hiệu lực hợp đồng bảo đảm trong cùng Điều với quy định đích.")
    if target_role == "uses_registration_time_alternative":
        return ("SUPPORTED", "Hai quy định dùng cùng mốc đăng ký trong phạm vi giao nhau đối với quyền "
                "sử dụng đất. Cạnh chỉ nối nhánh đăng ký của quy định đích.")
    return ("SUPPORTED", "Nguồn xác định thời điểm ghi nhận đăng ký đối với quyền sử dụng đất. "
            "Đích dùng thời điểm đăng ký để xác định hiệu lực đối kháng trong phần phạm vi giao nhau.")


def _reported_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        try:
            return datetime.strptime(value, "%d/%m/%Y").date()
        except ValueError:
            return None


def _incompatible_periods(source_period, target_period):
    source_start, source_end = source_period
    target_start, target_end = target_period
    return bool((source_end and target_start and source_end < target_start)
                or (target_end and source_start and target_end < source_start))


def relate(documents):
    """Match explicitly grounded provisions and output undirected semantic edges.

    A semantic edge only states that two provisions are tied by the same event;
    it carries no legal direction, so ``directed`` is false. ``source`` and
    ``target`` record which side the rule read as setting the event and which as
    using it, not an order of effect between the two documents.
    """
    roles = defaultdict(list)
    document_versions = defaultdict(set)
    documents_by_snapshot = {}
    for document in documents:
        key = document.get("document_id"), document.get("version_sha256")
        document_versions[document["number"]].add(key)
        documents_by_snapshot[key] = document
        for row in document["attributes"]:
            role = row["values"].get("semantic_role")
            if role:
                endpoint = {**row, "number": document["number"],
                            "version_sha256": document["version_sha256"], "path": document["path"],
                            "source_url": document.get("source_url"),
                            "identity_review": document.get("identity_review")}
                roles[role["code"]].append(endpoint)

    def identity_supported(endpoint):
        return (endpoint["document_id"].startswith("dataset:") and endpoint["number"]
                and endpoint["version_sha256"] and not endpoint["identity_review"]
                and len(document_versions[endpoint["number"]]) == 1)

    def article_key(endpoint):
        return endpoint["document_id"], endpoint["version_sha256"], endpoint["article"]

    def ambiguous_article(document):
        return "DUPLICATE_ARTICLE" in document.get("parser_warnings", [])

    @cache
    def reported_period(snapshot):
        document = documents_by_snapshot[snapshot]
        return (_reported_date(document.get("catalog_effective_from")),
                _reported_date(document.get("catalog_effective_to")))

    conditions_by_article = defaultdict(list)
    for condition in roles["contract_effective"]:
        conditions_by_article[article_key(condition)].append(condition)

    @cache
    def targets_by_group(group):
        return [(role, target) for role in group for target in roles[role]]

    decisions = []
    for source_role, target_roles in _TARGET_ROLES_BY_SOURCE.items():
        sources = roles[source_role]
        if not sources or not (targets := targets_by_group(target_roles)):
            continue
        scope = {"asset": "quyền sử dụng đất", "event": "đăng ký biện pháp bảo đảm"}
        if source_role == "sets_legacy_registration_time":
            scope["event"] = "đăng ký giao dịch bảo đảm"
        elif source_role == "sets_change_registration_time":
            scope["event"] = "đăng ký thay đổi do bổ sung tài sản thế chấp"
        for source in sources:
            source_snapshot = article_key(source)[:2]
            source_valid = identity_supported(source)
            source_ambiguous = ambiguous_article(documents_by_snapshot[source_snapshot])
            for target_role, target in targets:
                if source["document_id"] == target["document_id"]:
                    continue
                target_article = article_key(target)
                target_snapshot = target_article[:2]
                target_ambiguous = ambiguous_article(documents_by_snapshot[target_snapshot])
                conditions = [] if target_ambiguous else conditions_by_article.get(target_article, [])
                if not (source_valid and identity_supported(target)):
                    status, reason = "NEEDS_REVIEW", "Chưa xác minh định danh hoặc bản chụp ở hai đầu cạnh."
                elif source_ambiguous or target_ambiguous:
                    status, reason = "NEEDS_REVIEW", "Có nhãn Điều trùng trong bản chụp. Cần kiểm tra lại vị trí quy định."
                elif _incompatible_periods(reported_period(source_snapshot), reported_period(target_snapshot)):
                    status, reason = "NEEDS_REVIEW", "Các khoảng thời gian trong danh mục không giao nhau."
                else:
                    status, reason = _status_for_rule(source_role, target_role, source, target, conditions)
                decisions.append({
                    "id": f"{RULE_ID}:{source['id']}:{target['id']}",
                    "type": "SEMANTIC", "relation": "REGISTRATION_TIME_APPLIES", "rule_id": RULE_ID,
                    "directed": False, "status": status, "reason": reason,
                    "source_id": source["document_id"], "target_id": target["document_id"],
                    "source": source, "target": target, "scope": scope,
                    "context_evidence": conditions, "impact_status": "NOT_ASSESSED",
                })
    return decisions


_IMPACT_LIMITS = (
    "Nhận định giới hạn trong phạm vi quy tắc của cạnh; chưa kiểm chứng hồ sơ áp dụng thực tế.",
    "Chưa xác minh lịch sử hiệu lực của hai văn bản tại thời điểm chỉ dẫn có hiệu lực.",
)
_ENDPOINT_FIELDS = ("document_id", "number", "article", "clause", "point", "source_ref",
                    "start", "end", "quote", "version_sha256", "path")


def _endpoint_view(endpoint):
    return {field: endpoint.get(field) for field in _ENDPOINT_FIELDS}


def _single_span(text, value):
    """Locate value when it appears exactly once; ambiguity stays unresolved."""
    first = text.find(value)
    if first < 0 or text.find(value, first + 1) >= 0:
        return None
    return first, first + len(value)


def _touched_regions(regions, span):
    """Text Diff regions that overlap the span, insertions at its edges included."""
    start, end = span
    touched = []
    for region in regions:
        low, high = region["old_start"], region["old_end"]
        inserted = low == high and start <= low <= end
        overlapped = low < high and low < end and start < high
        if inserted or overlapped:
            touched.append(region)
    return touched


_UNIT_LEVELS = (("article", "Điều"), ("clause", "khoản"), ("point", "điểm"))
_SCOPE_UNRESOLVED_CODES = frozenset({
    "UNSUPPORTED_LOCATOR", "TARGET_NOT_UNIQUE", "UNSUPPORTED_COMPOUND_INSTRUCTION",
    "QUOTED_TARGET_MISMATCH", "TARGET_OTHER_DOCUMENT", "ADD_POSITION_UNKNOWN",
})


def _unresolved_scope(change):
    """Name why the instruction's own scope is not established, if it is not.

    A stated whole Điều is a scope: the instruction reaches the khoản and điểm
    inside it. A locator nobody could resolve is not, and stays under review.
    """
    applicability = change.get("applicability")
    if applicability and applicability != "APPLIES":
        return f"applicability = {applicability}"
    if change.get("operation") == "UNRESOLVED":
        return "chưa xác định thao tác của chỉ dẫn"
    codes = change.get("review_codes") or ([change["review_code"]] if change.get("review_code") else [])
    named = sorted(set(codes) & _SCOPE_UNRESOLVED_CODES)
    if named:
        return ", ".join(named)
    if not change.get("article"):
        return "chỉ dẫn không nêu Điều của đích"
    return None


def _other_unit(endpoint, change):
    """Name the first locator level both sides state and disagree on.

    Wording repeats between neighbouring units, so the locator decides whether
    an instruction reaches the provision this edge is grounded on.
    """
    for field, label in _UNIT_LEVELS:
        edge_value, change_value = endpoint.get(field), change.get(field)
        if edge_value and change_value and str(change_value) != str(edge_value):
            return f"{label} {change_value}"
    return None


def _impact(edge, change, status, reason, amended, related, **evidence):
    return {
        "status": status, "reason": reason, "change": change, "edge_id": edge.get("id"),
        "rule_id": edge.get("rule_id"), "scope": edge.get("scope"),
        "amended_provision": _endpoint_view(amended),
        "related_provision": _endpoint_view(related) if related else None,
        "limits": list(_IMPACT_LIMITS), **evidence,
    }


def amended_endpoint(edge, document_id):
    """Return (đầu bị sửa, đầu còn lại) because a semantic edge has no direction."""
    for near, far in (("source", "target"), ("target", "source")):
        endpoint = edge.get(near)
        if endpoint and endpoint.get("document_id") == document_id:
            return endpoint, edge.get(far)
    return None, None


def verify_change(edge, change):
    """Check only the supplied amendment instruction against this edge.

    The edge is undirected, so the instruction may amend either endpoint; the
    other endpoint is the provision that may have to be reviewed. With
    before_text, after_text and Text Diff, the check asks one question: does the
    change touch the wording this edge is grounded on? Anything the rule cannot
    settle stays NEEDS_REVIEW rather than becoming an impact claim.
    """
    amended, related = amended_endpoint(edge, change["target_id"])
    if edge["status"] != "SUPPORTED" or amended is None:
        return {"status": "NEEDS_REVIEW", "reason": "Chưa xác minh được liên kết với đích sửa."}
    if (change.get("target_version_sha256") is not None
            and change["target_version_sha256"] != amended.get("version_sha256")):
        return {"status": "NEEDS_REVIEW", "reason": "Bản chụp V1 không khớp cạnh ngữ nghĩa."}
    if (change.get("kind") == "RENAME_ONLY" and change["evidence"].get("quote")
            and change.get("article") and amended.get("article")):
        if str(change["article"]) != amended["article"]:
            return {
                "status": "NO_IMPACT_SHOWN",
                "reason": "Chỉ dẫn đổi tên cơ quan tại Điều khác chưa cho thấy thay đổi mốc đăng ký của cạnh.",
                "change": change, "edge_id": edge.get("id"),
            }
    role = (amended.get("values") or {}).get("semantic_role")
    before, after = change.get("before_text"), change.get("after_text")
    diff = change.get("text_diff")
    regions = diff.get("changes") if isinstance(diff, dict) else diff
    if not (role and role.get("value") and isinstance(before, str)
            and isinstance(after, str) and regions is not None):
        return {"status": "NEEDS_REVIEW", "reason": "Cần đối chiếu trước/sau trong phạm vi cạnh.",
                "change": change, "edge_id": edge.get("id")}
    unresolved = _unresolved_scope(change)
    if unresolved:
        return _impact(edge, change, "NEEDS_REVIEW",
                       f"Chưa đủ căn cứ xác định phạm vi chỉ dẫn ({unresolved}); "
                       "chưa rõ chỉ dẫn chạm tới đơn vị nào nên không xét tác động.",
                       amended, related)
    elsewhere = _other_unit(amended, change)
    if elsewhere:
        return _impact(edge, change, "NO_IMPACT_SHOWN",
                       f"Chỉ dẫn sửa {elsewhere} khác với vị trí quy định tạo cạnh; "
                       "trong phạm vi chỉ dẫn này chưa thấy tác động.",
                       amended, related)
    span = _single_span(before, role["value"])
    if span is None:
        return _impact(edge, change, "NEEDS_REVIEW",
                       "Không xác định được duy nhất vị trí quy định của cạnh "
                       "trong nội dung trước sửa đổi.", amended, related)
    role_before = {"quote": role["value"], "start": span[0], "end": span[1],
                   "code": role.get("code"), "label": ROLE_LABELS.get(role.get("code"))}
    touched = _touched_regions(regions, span)
    if not touched:
        return _impact(edge, change, "NO_IMPACT_SHOWN",
                       "Thay đổi không chạm phần quy định mà đầu kia của cạnh sử dụng.",
                       amended, related, role_before=role_before, changed_regions=[])
    found = _find_registration_role(after)
    if found is None or found[0] != role.get("code"):
        return _impact(edge, change, "NEEDS_REVIEW",
                       "Thay đổi chạm quy định của cạnh nhưng quy tắc hiện có không nhận dạng "
                       "được vai trò tương ứng trong nội dung sau sửa đổi.",
                       amended, related, role_before=role_before, changed_regions=touched)
    code, match = found
    after_span = _registration_span(match)
    role_after = {"quote": after_span["value"], "start": after_span["start"], "end": after_span["end"],
                  "code": code, "label": ROLE_LABELS.get(code)}
    if not sets_registration_event(role.get("code")):
        # The change sits on the side that uses the moment. The edge still points at
        # the provision that sets it, but nothing here shows that provision's own
        # application changes, so this is a reference to compare, not an impact.
        return _impact(edge, change, "NEEDS_REVIEW",
                       "Thay đổi nằm ở quy định sử dụng mốc. Quy định ở đầu kia là căn cứ "
                       "cần mở ra đối chiếu, nhưng chưa có bằng chứng cho thấy cách áp dụng "
                       "của chính quy định xác định mốc đổi theo.",
                       amended, related, role_before=role_before, role_after=role_after,
                       changed_regions=touched)
    if role_after["quote"] == role_before["quote"]:
        return _impact(edge, change, "NEEDS_REVIEW",
                       "Thay đổi chạm đoạn chứa quy định nhưng câu xác định mốc giữ nguyên; "
                       "cần rà soát phần thay đổi còn lại.",
                       amended, related, role_before=role_before, role_after=role_after,
                       changed_regions=touched)
    return _impact(edge, change, "POTENTIALLY_AFFECTED",
                   "Thay đổi nằm trong phần quy định mà đầu kia của cạnh sử dụng và nội dung "
                   "xác định mốc đã khác; cách áp dụng của quy định kia có thể đổi theo.",
                   amended, related, role_before=role_before, role_after=role_after,
                   changed_regions=touched)
