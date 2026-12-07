"""Source-bound extraction for non-Article bodies with explicit scope evidence.

Labels locate text; their presence, order and count are not legal requirements.
"""
import re
from .civil_semantic_graph import extract_block, classify_provision

NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)*)(?:[.)/]|\s*[-–])\s+\S")
LETTER = re.compile(r"^\s*([a-zđăâêôơư])[.)\-]\s+\S", re.I)
SECTION = re.compile(r"^\s*([IVXLCDM]+)[.\-/]\s+\S")
STOP = re.compile(r"^\s*(?:Nơi nhận\s*:|PHỤ LỤC|TM\.|KT\.|TL\.|TUQ\.|ĐÃ KÝ|\(Đã ký\))", re.I)
SIGNER_TITLE = re.compile(r"^(?:CHỦ TỊCH|BỘ TRƯỞNG|THỦ TƯỚNG)(?:\s+[A-ZĐÀ-Ỵ]+)*\s*$")
KIND = re.compile(r"^(?:CHỈ THỊ|THÔNG TƯ(?: LIÊN (?:TỊCH|NGÀNH|BỘ))?|NGHỊ QUYẾT)(?:\s*$|\s+(?:CỦA|SỐ|ỦY BAN|UỶ BAN|HỘI ĐỒNG|THỦ TƯỚNG|BỘ TRƯỞNG|CHỦ TỊCH)\b)", re.I)
AMENDMENT = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]\s+)?(?:Sửa đổi|Bổ sung|Thay thế|Bãi bỏ)\s+(?:một số|toàn bộ|nội dung|cụm từ|từ|điều|khoản|điểm|quy định|nghị định|thông tư|nghị quyết|quyết định|chỉ thị)\b", re.I)
BODY_START = re.compile(r"(?:như sau\s*:|quyết nghị\s*:|chỉ thị\s*:|yêu cầu\s*:|hướng dẫn\s*:)\s*$", re.I)


def source_lines(tree):
    for block in tree["source_blocks"]:
        if block["kind"] != "PARAGRAPH":
            continue
        offset = 0
        for line in block["text"].splitlines(keepends=True):
            text = line.rstrip("\r\n")
            yield block["source_ref"], offset, offset + len(text), text
            offset += len(line)


def body_lines(tree):
    """Filter quotations and terminal regions before considering body labels."""
    title_found = False
    body_started = False
    depth = 0
    straight_quote = False
    for index, (ref,start,end,text) in enumerate(source_lines(tree)):
        was_quoted = depth > 0 or straight_quote
        depth = max(0, depth + text.count("“") + text.count("«") - text.count("”") - text.count("»"))
        if text.count('"') % 2: straight_quote = not straight_quote
        if was_quoted or depth or straight_quote or any(c in text for c in '“”"«»'):
            continue
        if not title_found:
            if index >= 35: return
            title_found = bool(KIND.match(text.strip()))
            continue
        if STOP.match(text) or (body_started and SIGNER_TITLE.match(text.strip())): return
        if NUMBER.match(text) or LETTER.match(text) or SECTION.match(text) or BODY_START.search(text):
            body_started = True
        yield ref,start,end,text


def numbered_segments(tree):
    """Return scoped source paragraphs, including single items or unnumbered bodies."""
    if tree["articles"]:
        return []
    lines = list(body_lines(tree))
    if any(AMENDMENT.match(text) for _,_,_,text in lines):
        return []
    result = []
    active = False
    section = None
    label = None
    boundary = None
    for ref,start,end,text in lines:
        if BODY_START.search(text):
            active = True
            boundary = "EXPLICIT_BODY_MARKER"
            label = None
            continue
        section_match = SECTION.match(text)
        number_match = NUMBER.match(text)
        letter_match = LETTER.match(text)
        source_label = None
        if section_match:
            section = section_match.group(1)
            label = None
            active = True
            boundary = "SOURCE_SECTION_LABEL"
            continue
        if number_match or letter_match:
            label = (number_match or letter_match).group(1)
            source_label = label
            active = True
            boundary = "SOURCE_ITEM_LABEL"
        if active and text.strip() and not text.lstrip().lower().startswith("căn cứ"):
            result.append(dict(source_ref=ref,start=start,end=end,quote=text,unit_label=label,section_label=section,source_line_label=source_label,scope_evidence=boundary))
    return result


def extract_numbered_attributes(tree, document_id):
    for segment in numbered_segments(tree):
        values = extract_block(segment["quote"], segment["start"])
        labels = classify_provision(segment["quote"], segment["start"])
        if any(v["status"] == "FOUND" for v in values.values()):
            yield dict(id=f"{document_id}:{segment['source_ref']}:{segment['start']}:{segment['end']}",document_id=document_id,article=None,clause=None,point=None,extraction_scope="SOURCE_BODY",structure_rule="LEGACY_SOURCE_BODY_V2",**segment,values=values,semantic_labels=labels)
