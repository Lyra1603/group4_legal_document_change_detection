"""Paired legal roles for candidate retrieval. Each anchor names one regulatory function."""
import re

# demand and supply must refer to the same function, not just the same document topic.
PAIRS = {
    ("SD-01", "THIRD_PARTY"): (
        r"(?:đối với|quyền của|thiệt hại cho) bên thứ ba",
        r'^\s*(?:\d+[.)]\s*)?[“"]?bên thứ ba[”"]? (?:được hiểu )?là (?:người|tổ chức|cá nhân)'),
    ("SD-02", "APPLICANT"): (
        r"người yêu cầu đăng ký(?: \w+){0,4} là người được (?:ủy|uỷ) quyền",
        r"người yêu cầu đăng ký (?:bao gồm|là) (?:bên|tổ chức|cá nhân|người có)"),
    ("SD-03", "LAND_ASSET"): (
        r"(?:thế chấp|chuyển nhượng|định giá|đăng ký) tài sản gắn liền với đất",
        r"tài sản gắn liền với đất (?:bao gồm|gồm các loại)"),
    ("SD-04", "REFUSAL_REGISTRATION"): (
        r"(?:có|thuộc) (?:một trong các )?căn cứ từ chối đăng ký",
        r"từ chối đăng ký (?:khi|nếu|trong trường hợp)"),
    ("SD-05", "INSURANCE_DISCLOSURE"): (
        r"yêu cầu doanh nghiệp bảo hiểm [^.;]{0,50}cung cấp (?:các )?thông tin [^.;]{0,80}hợp đồng bảo hiểm",
        r"cung cấp (?:đầy đủ )?thông tin [^.;]{0,55}hợp đồng bảo hiểm và giải thích"),
    ("SD-10", "CERTIFICATE_USE"): (
        r"phạt tiền [^;]{1,200}sử dụng (?:mẫu )?giấy chứng nhận bảo hiểm [^;]{0,65}không đúng quy định",
        r"(?:phải|có nghĩa vụ) sử dụng mẫu giấy chứng nhận bảo hiểm theo quy định"),
    ("SD-06", "INFORMATION"): (
        r"cung cấp thông tin về [^.;]{1,125}được thực hiện theo (?:quy định|thời hạn)",
        r"cung cấp thông tin [^.;]{0,80}(?:ngay trong ngày|trong thời hạn \d+ ngày|chậm nhất \d+ ngày)"),
    ("SD-07", "INSURANCE_LIMIT"): (
        r"(?:trong phạm vi|không vượt quá|theo) mức trách nhiệm bảo hiểm",
        r"mức trách nhiệm bảo hiểm [^.;]*(?:là|bằng) [\d.,]+(?: triệu| tỷ)? đồng"),
    ("SD-08", "INFORMATION"): (
        r"cung cấp thông tin về [^.;]{1,125}được thực hiện theo (?:quy định|thủ tục)",
        r"(?:nộp|gửi) đơn yêu cầu [^.;]{0,90}cung cấp thông tin"),
    ("SD-09", "MORTGAGE_REGISTRATION"): (
        r"(?:không làm thay đổi|không thay đổi|tính từ) thời điểm đăng ký thế chấp",
        r"(?:quyền sử dụng đất|tài sản gắn liền với đất)[^.;]{0,90}thời điểm đăng ký(?: giao dịch bảo đảm)? là"),
    ("SD-11", "REGISTRATION_FEE"): (
        r"(?:phải|có nghĩa vụ) nộp lệ phí đăng ký",
        r"(?:không áp dụng thu|miễn|không thu) lệ phí đăng ký"),
    ("SD-12", "VEHICLE_OWNER"): (
        r"chủ xe cơ giới (?:không được|phải|có nghĩa vụ) [^.;]{0,90}bảo hiểm",
        r"chủ xe cơ giới tham gia giao thông trên (?:lãnh thổ|địa bàn)"),
}
RULES = [(rule, name, side, re.compile(r'(?<!\w)(?:'+expr+r')(?!\w)', re.I))
         for (rule, name), pair in PAIRS.items() for side, expr in enumerate(pair)]


def role_terms(raw, visible, start):
    for rule, name, side, pattern in RULES:
        # Permit quoted definition heads only; keep quoted provisions masked.
        text = raw if rule == "SD-01" and side else visible
        match = pattern.search(text)
        if match and re.search(r"\b(?:không|chưa)\s+$", text[:match.start()], re.I):
            continue
        if match and rule == "SD-07":
            # A generic ceiling cannot distinguish bodily injury from property loss.
            kinds = [kind for kind, expr in (("PERSON", r"thiệt hại về người|thân thể|tính mạng"),
                                             ("PROPERTY", r"thiệt hại về tài sản"))
                     if re.search(expr, text, re.I)]
            if len(kinds) != 1:
                continue
            name += ":" + kinds[0]
        if match:
            yield dict(raw=raw[match.start():match.end()], start=start+match.start(),
                       end=start+match.end(), normalized=rule+":"+name, side=side)
