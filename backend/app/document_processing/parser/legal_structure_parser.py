#!/usr/bin/env python3
"""Tách cấu trúc Điều - Khoản - Điểm từ DOCX, Python >= 3.10, không cần pip.

CLI (chạy ở thư mục gốc dự án):
    python backend/app/document_processing/parser/legal_structure_parser.py input.docx output.json
API:
    from backend.app.document_processing.parser.legal_structure_parser import parse_docx
    result = parse_docx("input.docx")

Đầu ra schema_version=1.0: articles, attachments, outside, source_blocks, warnings, summary.
Thân văn bản được cắt tại 'Nơi nhận' hoặc 'PHỤ LỤC' đầu tiên sau Điều cuối;
phần sau đó đưa vào outside với region AFTER_BODY, không gán vào Điều nào.
"Quy định/Quy chế/Điều lệ" ban hành kèm theo đánh số lại từ Điều 1, nên các Điều
của nó nằm riêng trong attachments, không trộn với Điều của văn bản ban hành.
Khối trích dẫn “…” được đóng theo cặp ngoặc. Nếu nguồn không đóng ngoặc, parser
đóng khối trước tiêu đề Điều hoặc khoản hết hiệu lực và ghi UNCLOSED_QUOTATION.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = "{" + NS["w"] + "}"
LETTERS = "aăâbcdđeêghiklmnoôơpqrstuưvxy"
SUFFIX = f"[{LETTERS}]"
ARTICLE = re.compile(rf"^Điều\s+([0-9]+{SUFFIX}*)\s*[.:]\s*(.*)$", re.IGNORECASE)
CLAUSE = re.compile(rf"^([0-9]+{SUFFIX}*)\.(?:\s+|(?=[^\W\d]))(.*)$", re.IGNORECASE)
POINT = re.compile(rf"^([{LETTERS}][0-9]*)\)\s*(.*)$", re.IGNORECASE)
NUMERIC_POINT = re.compile(r"^(\d+\.\d+)\.\s+(.*)$")
SECTION = re.compile(r"^(?:Phần|Chương|Mục|Tiểu mục)\s+(?:[IVXLCDM]+|[0-9]+|thứ\s+\S+)(?:\s|[.:]|$)", re.IGNORECASE)
ANNEX = re.compile(r"^\s*PHỤ LỤC(?:\s+[IVXLCDM0-9]+)?\s*[.:]?\s*$", re.IGNORECASE)
SIGNATURE = re.compile(r"^(?:Nơi nhận\s*:|(?:TM\.|KT\.|TL\.|TUQ\.)\s+)", re.IGNORECASE)
NOI_NHAN = re.compile(r"(?:^|\n)\s*Nơi nhận\s*:", re.IGNORECASE)
# Khoản hết hiệu lực của Điều 24 (văn bản gốc), không phải nội dung trích dẫn.
EXPIRY_CLAUSE = re.compile(r"^3\.\s*Các văn bản, quy định sau đây hết hiệu lực", re.IGNORECASE)


def _text(element: ET.Element) -> str:
    """Đọc chữ hiển thị, kể cả hyperlink; bỏ chữ đã đánh dấu xóa."""
    out = []

    def visit(el):
        if el.tag in {W + "del", W + "moveFrom"}:
            return
        if el.tag == W + "t":
            out.append(el.text or "")
        elif el.tag == W + "tab":
            out.append("\t")
        elif el.tag in {W + "br", W + "cr"}:
            out.append("\n")
        else:
            for child in el:
                visit(child)

    visit(element)
    return "".join(out)


# The package may include images and embedded media; allow considerably more
# for those parts than for the only entry we expand and parse below.
MAX_DOCX_ENTRIES = 2048
MAX_DOCX_ENTRY_BYTES = 64 * 1024 * 1024
MAX_DOCX_TOTAL_EXPANDED_BYTES = 128 * 1024 * 1024
MAX_DOCX_DOCUMENT_XML_BYTES = 16 * 1024 * 1024


class DOCXResourceLimitError(ValueError):
    """The document package exceeds a budget before XML parsing."""


class _DocumentTree(ET.TreeBuilder):
    # WordprocessingML has no need for DTDs. Reject declarations before
    # expanding any entities, including in UTF-16 input.
    def doctype(self, name, pubid, system):
        raise ValueError("DOCX chứa khai báo DTD không được hỗ trợ.")


def _bounded_document_xml(archive: zipfile.ZipFile) -> bytes:
    entries = archive.infolist()
    if len(entries) > MAX_DOCX_ENTRIES:
        raise DOCXResourceLimitError("DOCX có quá nhiều mục trong gói.")
    total = 0
    document = None
    for entry in entries:
        size = entry.file_size
        total += size
        if size > MAX_DOCX_ENTRY_BYTES or total > MAX_DOCX_TOTAL_EXPANDED_BYTES:
            raise DOCXResourceLimitError("DOCX vượt giới hạn kích thước giải nén.")
        if entry.filename == "word/document.xml":
            if document is not None:
                raise ValueError("DOCX có nhiều mục word/document.xml.")
            document = entry
    if document is None:
        raise ValueError("DOCX không có mục word/document.xml.")
    if document.file_size > MAX_DOCX_DOCUMENT_XML_BYTES:
        raise DOCXResourceLimitError("DOCX có word/document.xml vượt giới hạn kích thước.")
    if document.flag_bits & 1:
        raise ValueError("Không thể đọc DOCX được mã hóa.")
    try:
        with archive.open(document) as stream:
            raw = stream.read(MAX_DOCX_DOCUMENT_XML_BYTES + 1)
    except NotImplementedError:
        raise ValueError("DOCX dùng phương thức nén không được hỗ trợ.") from None
    if len(raw) > MAX_DOCX_DOCUMENT_XML_BYTES:
        raise DOCXResourceLimitError("DOCX có word/document.xml vượt giới hạn kích thước.")
    return raw


def read_docx_blocks(path):
    """Read bounded source blocks from a DOCX path or binary file object."""
    blocks, warnings = [], []
    with zipfile.ZipFile(path) as archive:
        parser = ET.XMLParser(target=_DocumentTree())
        body = ET.fromstring(_bounded_document_xml(archive), parser=parser).find("w:body", NS)
        if body is None:
            raise ValueError("DOCX không có w:body.")
        if body.find(".//w:del", NS) is not None or body.find(".//w:ins", NS) is not None:
            warnings.append({"code": "TRACKED_CHANGES", "message": "Đọc chữ ở trạng thái chấp nhận thay đổi; cần kiểm tra bản Word có track changes.", "source_refs": []})

        def read_children(parent):
            for el in parent:
                if el.tag == W + "p":
                    ref = f"block:{len(blocks) + 1}"
                    blocks.append({"source_ref": ref, "kind": "PARAGRAPH", "text": _text(el)})
                    if el.find("w:pPr/w:numPr", NS) is not None:
                        warnings.append({"code": "AUTO_NUMBERING", "message": "Paragraph có đánh số Word; nhãn không có trong chữ có thể chưa được tách.", "source_refs": [ref]})
                elif el.tag == W + "tbl":
                    rows = []
                    for row in el.findall("w:tr", NS):
                        rows.append("\t".join("\n".join(_text(p) for p in cell.iter(W + "p")) for cell in row.findall("w:tc", NS)))
                    blocks.append({"source_ref": f"block:{len(blocks) + 1}", "kind": "TABLE", "text": "\n".join(rows)})
                elif el.tag == W + "sdt":
                    content = el.find("w:sdtContent", NS)
                    if content is not None:
                        read_children(content)
                elif el.tag not in {W + "sectPr"}:
                    if _text(el).strip():
                        blocks.append({"source_ref": f"block:{len(blocks) + 1}", "kind": "UNSUPPORTED", "text": _text(el)})
                        warnings.append({"code": "UNSUPPORTED_BLOCK", "message": "Giữ chữ của khối Word chưa hỗ trợ; không tách cấu trúc khối này.", "source_refs": [blocks[-1]["source_ref"]]})

        try:
            read_children(body)
        except RecursionError:
            raise DOCXResourceLimitError("Cấu trúc XML của DOCX lồng quá sâu.") from None
    return blocks, warnings


_read_docx = read_docx_blocks  # Compatibility for prior parser users.


ATTACHED_KIND = r"(QU[YI] ĐỊNH|QU[YI] CHẾ|ĐIỀU LỆ|QU[YI] TRÌNH|NỘI QUY)"
# The kind alone on its line, or the whole title in capitals: "QUY ĐỊNH VỀ QUẢN LÝ …".
ATTACHED_TITLE = re.compile(rf"^{ATTACHED_KIND}(?=$|\s)")
# Each recital is a paragraph of its own: a quote left open in one ("Về thi hành
# Luật…” closed by a straight mark) does not swallow the articles after it.
RECITAL = re.compile(r"^\s*(?:Căn cứ|Xét|Theo đề nghị)\s", re.IGNORECASE)


def _attached_kind(line):
    line = unicodedata.normalize("NFC", line)
    match = ATTACHED_TITLE.match(line)
    return match[1] if match and line.isupper() else None


def _outer_articles(lines):
    """(line index, label) of article headings outside curly quotes."""
    depth, found = 0, []
    for i, text in enumerate(lines):
        match = ARTICLE.match(unicodedata.normalize("NFC", text.strip())) if depth <= 0 else None
        if match:
            found.append((i, match[1]))
        depth = max(0, depth + text.count("“") - text.count("”")) if found or not RECITAL.match(text) else 0
    return found


def _resumes(articles, i):
    """True when the articles go on counting after line i.

    "TM. ỦY BAN NHÂN DÂN" or "Nơi nhận:" printed as a sample inside Điều 14 is
    followed by Điều 15. The real signature is followed by nothing, or by an
    attachment that starts again at Điều 1.
    """
    before = [label for at, label in articles if at < i]
    after = [label for at, label in articles if at > i]
    return bool(before and after) and after[0] == str(int(re.match(r"\d+", before[-1])[0]) + 1)


def _attachment_starts(blocks):
    """Indexes of attached regulations: a title line, then Điều 1 again."""
    texts = [b["text"] if b["kind"] == "PARAGRAPH" else "" for b in blocks]
    firsts = [next((line.strip() for line in text.splitlines() if line.strip()), "") for text in texts]
    articles = _outer_articles(texts)
    starts, depth = [], 0
    for i, first in enumerate(firsts):
        first = unicodedata.normalize("NFC", first)
        if depth <= 0 and ANNEX.match(first):
            break  # a model charter inside a Phụ lục is not the attached regulation
        following = next((label for at, label in articles if at > i), None)
        if depth <= 0 and _attached_kind(first) and following == "1" and any(at < i for at, _ in articles):
            starts.append(i)
        recital = RECITAL.match(texts[i]) and not any(at < i for at, _ in articles)
        depth = 0 if recital else max(0, depth + texts[i].count("“") - texts[i].count("”"))
    # Two titles before the same Điều 1 ("QUY ĐỊNH" on a cover page) are one attachment.
    return [i for n, i in enumerate(starts)
            if n == 0 or any(starts[n - 1] < at < i for at, _ in articles)]


def _cut_at_annex(blocks):
    """Cắt tại Nơi nhận/PHỤ LỤC đầu tiên xuất hiện ngoài trích dẫn."""
    quote_depth = 0
    articles = _outer_articles([b["text"] for b in blocks])

    for i, block in enumerate(blocks):
        text = block["text"]

        # PHỤ LỤC chỉ được coi là ranh giới khi đang ở ngoài trích dẫn.
        if (
            block["kind"] == "PARAGRAPH"
            and quote_depth <= 0
            and ANNEX.match(text.strip())
        ):
            return blocks[:i], blocks[i:]

        # Tìm Nơi nhận và xác định trạng thái trích dẫn ngay tại vị trí đó.
        match = NOI_NHAN.search(text)
        if match:
            depth_at_match = quote_depth
            for char in text[:match.start()]:
                if char == "“":
                    depth_at_match += 1
                elif char == "”":
                    depth_at_match -= 1

            if depth_at_match <= 0 and not _resumes(articles, i):
                return blocks[:i], blocks[i:]

        # Cập nhật trạng thái ngoặc cho block kế tiếp.
        for char in text:
            if char == "“":
                quote_depth += 1
            elif char == "”":
                quote_depth -= 1
        if RECITAL.match(text) and not any(at < i for at, _ in articles):
            quote_depth = 0

    return blocks, []


# PDF conversion may print "như sau: \ta) Một…" on one line: the tab stood for a new paragraph.
TABBED_UNIT = re.compile(rf"(?<=[.:;])( *\t\s*)(?=(?:[{LETTERS}]\)|\d+\.)\s)", re.IGNORECASE)


def _lines(blocks):
    lines = []
    for block in blocks:
        if block["kind"] != "PARAGRAPH":
            lines.append({"source_ref": block["source_ref"], "start": 0, "end": len(block["text"]), "text": block["text"], "kind": block["kind"]})
            continue
        offset = 0
        pieces = [part for line in block["text"].splitlines(keepends=True) for part in _at_tabbed_units(line)]
        for line in pieces or [""]:
            end = offset + len(line.rstrip("\r\n"))
            lines.append({"source_ref": block["source_ref"], "start": offset, "end": end, "text": block["text"][offset:end], "kind": "PARAGRAPH"})
            offset += len(line)
    return lines


def _at_tabbed_units(line):
    cuts = [0, *(found.end() for found in TABBED_UNIT.finditer(line)), len(line)]
    return [line[a:b] for a, b in zip(cuts, cuts[1:])]


def _trim(line):
    left = len(line["text"]) - len(line["text"].lstrip())
    right = len(line["text"].rstrip())
    return {**line, "text": line["text"][left:right], "start": line["start"] + left, "end": line["start"] + right}


def _recognize(text):
    t = unicodedata.normalize("NFC", text)
    for kind, pattern in (("ARTICLE", ARTICLE), ("CLAUSE", CLAUSE), ("POINT", POINT)):
        match = pattern.match(t)
        if match:
            return kind, match.group(1), match.group(2)
    return None


def _instruction(text):
    found = _recognize(text)
    return bool(found and re.match(r"(?:Sửa đổi|Bổ sung|Bãi bỏ|Thay thế)\b", found[2], re.IGNORECASE))


def _scan_quote(lines, start, quoted, stop_on_outer_heading):
    """Gom các dòng từ start cho đến khi cặp ngoặc “” cân bằng.

    stop_on_outer_heading=False: chỉ dựa vào cặp ngoặc (dùng khi trích dẫn đóng đúng).
    stop_on_outer_heading=True: thêm điều kiện ngắt tại tiêu đề Điều/khoản hết hiệu lực
    (dùng khi nguồn thiếu dấu đóng).
    Trả về (gathered, closed, j) với j là chỉ số dòng dừng.
    """
    depth = 0
    gathered = []
    closed = False
    j = start
    while j < len(lines):
        part = lines[j]
        if j > start and not quoted and stop_on_outer_heading:
            ptxt = _trim(part)["text"]
            if ARTICLE.match(ptxt) or EXPIRY_CLAUSE.match(ptxt):
                break
        gathered.append(part)
        for ch in part["text"]:
            if ch == "“":
                depth += 1
            elif ch == "”":
                depth -= 1
        if depth <= 0:
            closed = True
            break
        j += 1
    return gathered, closed, j


class _Parser:
    def __init__(self, blocks, document_id):
        self.blocks = {b["source_ref"]: b for b in blocks}
        self.document_id = document_id
        self.warnings = []
        self.counter = 0

    def warn(self, code, message, lines):
        self.warnings.append({"code": code, "message": message, "source_refs": list(dict.fromkeys(x["source_ref"] for x in lines))})

    def node(self, kind, label=None, heading=None):
        self.counter += 1
        return {"node_id": f"{self.document_id}:n{self.counter}", "kind": kind, "label": label, "heading": heading, "segments": [], "children": []}

    @staticmethod
    def add(node, line):
        node["segments"].append({k: line[k] for k in ("source_ref", "start", "end")})

    def parse(self, lines, quoted=False):
        root = self.node("QUOTED_CONTENT" if quoted else "BODY")
        outside = []
        article = clause = point = None
        section_title_pending = False
        outer = [] if quoted else _outer_articles([x["text"] for x in lines])
        i = 0
        while i < len(lines):
            raw = lines[i]
            line = _trim(raw)
            t = line["text"]
            current = point or clause or article or root
            if not t:
                i += 1
                continue

            # Phần ký tên và nội dung phía sau thuộc AFTER_BODY, không thuộc Điều cuối.
            if not quoted and article is not None and SIGNATURE.match(t) and not _resumes(outer, i):
                outside.extend(
                    {"region": "AFTER_BODY", **part}
                    for part in lines[i:]
                )
                break

            if raw["kind"] != "PARAGRAPH":
                if not quoted and (article is None or NOI_NHAN.search(t)):
                    outside.append({"region": "BEFORE_BODY" if article is None else "AFTER_BODY", **raw})
                else:
                    self.add(current, raw)
                    self.warn("TABLE_NOT_PARSED", "Giữ khối nguồn; chưa phân tách cấu trúc bên trong bảng/khối đặc biệt.", [raw])
                i += 1
                continue
            if t.startswith("“"):
                # Ưu tiên cặp ngoặc: Điều bên trong trích dẫn hợp lệ không làm đóng khối.
                gathered, closed, j = _scan_quote(lines, i, quoted, stop_on_outer_heading=False)
                if not closed:
                    # Nguồn thiếu dấu đóng: quay về quy tắc ngắt tại tiêu đề Điều ngoài.
                    gathered, closed, j = _scan_quote(lines, i, quoted, stop_on_outer_heading=True)
                    self.warn("UNCLOSED_QUOTATION", "Ngoặc trích dẫn không đóng trong nguồn; khối được đóng trước tiêu đề Điều hoặc khoản hết hiệu lực, cần kiểm tra.", gathered)
                q = self.node("QUOTATION")
                current["children"].append(q)
                for part in gathered:
                    self.add(q, part)
                inner = [dict(x) for x in gathered]
                first = _trim(inner[0])
                inner[0] = {**first, "text": first["text"][1:], "start": first["start"] + 1}
                if closed:
                    last = inner[-1]
                    pos = last["text"].rfind("”")
                    if pos >= 0:
                        inner[-1] = {**last, "text": last["text"][:pos], "end": last["start"] + pos}
                subtree, _ = self.parse(inner, quoted=True)
                q["quoted_structure"] = subtree
                i = j + 1 if closed else j
                continue
            if t.startswith('"'):
                self.warn("STRAIGHT_QUOTE", "Dòng bắt đầu bằng ngoặc kép thẳng; giữ nội dung, không tách nhãn bên trong dòng này.", [raw])
                self.add(current, raw)
                i += 1
                continue
            if SECTION.match(t):
                if quoted:
                    self.add(current, raw)
                else:
                    outside.append({"region": "SECTION_HEADING", **raw})
                    section_title_pending = not bool(re.search(r"[.:]\s*\S", t))
                    clause = point = None
                i += 1
                continue
            if section_title_pending:
                if not _recognize(t):
                    outside.append({"region": "SECTION_TITLE", **raw})
                    section_title_pending = False
                    i += 1
                    continue
                section_title_pending = False
            found = _recognize(t)
            if not quoted and found and not _instruction(t) and article is not None:
                expected = str(int(re.match(r"[0-9]+", article["label"])[0]) + 1)
                owner = point or clause
                instruction = "\n".join(self.blocks[s["source_ref"]]["text"][s["start"]:s["end"]] for s in owner["segments"]) if owner else ""
                previous_quote = bool(owner and owner["children"] and owner["children"][-1]["kind"] == "QUOTATION")
                is_outer_article = found[0] == "ARTICLE" and found[1] == expected
                if previous_quote and not is_outer_article and not EXPIRY_CLAUSE.match(t) and re.search(r"(?:sửa đổi|bổ sung).*như sau\s*:\s*$", instruction, re.IGNORECASE):
                    gathered = []
                    j = i
                    while j < len(lines):
                        candidate = _recognize(_trim(lines[j])["text"])
                        if j > i and candidate:
                            next_article = candidate[0] == "ARTICLE" and candidate[1] == expected
                            next_instruction = _instruction(_trim(lines[j])["text"])
                            if next_article or next_instruction:
                                break
                        gathered.append(lines[j])
                        j += 1
                    q = self.node("QUOTATION")
                    q["boundary_basis"] = "INFERRED_NEEDS_REVIEW"
                    current["children"].append(q)
                    for part in gathered:
                        self.add(q, part)
                    q["quoted_structure"], _ = self.parse(gathered, quoted=True)
                    self.warn("INFERRED_QUOTATION", "Nhãn tiếp diễn sau đoạn trích thiếu ngoặc mở; tách thành nội dung trích theo chỉ dẫn trước đó, cần kiểm tra ranh giới.", gathered)
                    i = j
                    continue
            # Older documents label points as 1.1., 1.2. under khoản 1.
            # Require the explicit prefix to match the current parent clause.
            numeric = NUMERIC_POINT.match(t)
            if not found and clause is not None and numeric and numeric[1].split('.')[0] == clause['label']:
                found = ('POINT', numeric[1], numeric[2])
            if found:
                kind, label, heading = found
                if kind == "ARTICLE":
                    if any(n["kind"] == kind and n["label"].lower() == label.lower() for n in root["children"]):
                        self.warn("DUPLICATE_ARTICLE", f"Lặp nhãn Điều {label}; giữ các node riêng, không ghi đè.", [raw])
                    article = self.node(kind, label, heading)
                    root["children"].append(article)
                    clause = point = None
                    self.add(article, raw)
                elif kind == "CLAUSE" and (article is not None or quoted):
                    parent = article or root
                    if any(n["kind"] == kind and n["label"].lower() == label.lower() for n in parent["children"]):
                        self.warn("DUPLICATE_CLAUSE", f"Lặp nhãn Khoản {label} trong cùng cấp; cần kiểm tra ranh giới.", [raw])
                    clause = self.node(kind, label)
                    parent["children"].append(clause)
                    point = None
                    self.add(clause, raw)
                elif kind == "POINT" and (clause is not None or quoted):
                    parent = clause or article or root
                    if any(n["kind"] == kind and n["label"].lower() == label.lower() for n in parent["children"]):
                        self.warn("DUPLICATE_POINT", f"Lặp nhãn Điểm {label} trong cùng cấp; cần kiểm tra ranh giới.", [raw])
                    point = self.node(kind, label)
                    parent["children"].append(point)
                    self.add(point, raw)
                else:
                    self.warn("ORPHAN_LABEL", "Gặp nhãn nhưng chưa có cấp cha phù hợp; giữ nguyên, không tự tạo cha.", [raw])
                    if article is None and not quoted:
                        outside.append({"region": "BEFORE_BODY", **raw})
                    else:
                        self.add(current, raw)
            elif article is None and not quoted:
                outside.append({"region": "BEFORE_BODY", **raw})
            else:
                self.add(current, raw)
            i += 1
        return root, outside

    def finish(self, node):
        spans = list(node["segments"])
        for child in node["children"]:
            self.finish(child)
            spans.extend(child.pop("_all_segments"))
        if "quoted_structure" in node:
            self.finish(node["quoted_structure"])
            node["quoted_structure"].pop("_all_segments", None)
        spans.sort(key=lambda x: (int(x["source_ref"].split(":")[1]), x["start"]))
        node["source_refs"] = list(dict.fromkeys(s["source_ref"] for s in spans))
        node["full_text"] = "\n".join(self.blocks[s["source_ref"]]["text"][s["start"]:s["end"]] for s in spans)
        node["_all_segments"] = spans


def parse_docx(input_path: str | Path, document_id: str | None = None) -> dict:
    """Đọc DOCX thành dict JSON; không sửa file đầu vào, không gọi mạng/AI."""
    path = Path(input_path)
    if path.suffix.lower() != ".docx":
        raise ValueError("Chỉ nhận .docx; PDF cần được chuyển đổi trước.")
    with path.open("rb") as stream:
        if stream.read(64).startswith(b"version https://git-lfs.github.com/spec/v1"):
            raise ValueError(f"{path.name} là con trỏ Git LFS. Hãy chạy git lfs pull để tải DOCX.")
    document_id = document_id or "doc_" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    blocks, warnings = read_docx_blocks(path)
    starts = _attachment_starts(blocks)
    end = starts[0] if starts else len(blocks)
    body, tail = _cut_at_annex(blocks[:end])
    tail = tail + blocks[end:]
    parser = _Parser(blocks, document_id)
    root, outside = parser.parse(_lines(body))
    outside.extend({"region": "AFTER_BODY", **x} for b in tail for x in _lines([b]))
    parser.finish(root)
    root.pop("_all_segments", None)
    articles = [n for n in root["children"] if n["kind"] == "ARTICLE"]
    if not articles:
        parser.warn("NO_ARTICLES", "Không tìm thấy Điều dạng 'Điều N.' trong thân chính.", [])
    warnings.extend(parser.warnings)
    attachments = []
    for start, stop in zip(starts, starts[1:] + [len(blocks)]):
        parser.warnings = []
        attached, _ = parser.parse(_lines(_cut_at_annex(blocks[start:stop])[0]))
        parser.finish(attached)
        title = next(x.strip() for x in blocks[start]["text"].splitlines() if x.strip())
        attachments.append({"title": _attached_kind(title),
                            "source_ref": blocks[start]["source_ref"],
                            "articles": [n for n in attached["children"] if n["kind"] == "ARTICLE"],
                            "warnings": parser.warnings})

    def count(nodes):
        result = {"articles": 0, "clauses": 0, "points": 0, "quotations": 0}
        names = {"ARTICLE": "articles", "CLAUSE": "clauses", "POINT": "points", "QUOTATION": "quotations"}
        for node in nodes:
            if node["kind"] in names:
                result[names[node["kind"]]] += 1
            sub = count(node["children"])
            for k in result:
                result[k] += sub[k]
        return result

    return {"schema_version": "1.0", "document_id": document_id, "filename": path.name,
            "status": "FAILED" if not articles else ("PARTIAL" if warnings else "SUCCESS"),
            "articles": articles, "attachments": attachments, "outside": outside, "source_blocks": blocks,
            "warnings": warnings, "summary": count(articles)}


def main():
    ap = argparse.ArgumentParser(description="Tách Điều-Khoản-Điểm: DOCX -> JSON, không dùng AI.")
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--document-id")
    ap.add_argument("--overwrite", action="store_true", help="Cho phép ghi đè JSON đã có.")
    args = ap.parse_args()
    try:
        if args.output.resolve() == args.input.resolve():
            raise ValueError("Đầu ra phải khác file đầu vào.")
        result = parse_docx(args.input, args.document_id)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w" if args.overwrite else "x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        print(json.dumps({"output": str(args.output), "status": result["status"], **result["summary"], "warnings": len(result["warnings"])}, ensure_ascii=False))
        return 2 if result["status"] == "FAILED" else 0
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as exc:
        print(f"Lỗi: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
