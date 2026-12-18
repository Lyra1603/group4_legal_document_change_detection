"""Structural data quality validation for legal DOCX documents.

Ported from Group 7's legal-validation.ts and adapted for DOCX coverage
plus amendment document exceptions (e.g., Dieu 15a, khoan 6b, non-contiguous quotes).
"""

from __future__ import annotations

import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Literal
from xml.etree import ElementTree as ET

IssueSeverity = Literal["ERROR", "WARNING"]
SortKey = tuple[int, tuple[tuple[int, int], ...], int]

POINT_LETTERS = "a b c d đ e g h i k l m n o p q r s t u v x y".split(" ")
ORDINALS = ["nhất", "hai", "ba", "tư", "năm", "sáu", "bảy", "tám", "chín", "mười"]
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}

_SUFFIX_LETTERS = "a-zđăâêôơư"
_ARABIC_RE = re.compile(rf"^(\d+)(?:([{_SUFFIX_LETTERS}]+)(\d+)?)?$", re.IGNORECASE)
_ORDINAL_RE = re.compile(r"^thứ\s+([^\W\d_]+)$", re.IGNORECASE)
_ROMAN_RE = re.compile(r"^[IVXLC]+$", re.IGNORECASE)
_SUFFIX_RE = re.compile(rf"[{_SUFFIX_LETTERS}]+\d*$", re.IGNORECASE)
_POINT_KEY_RE = re.compile(r"^([a-zđ]+)(\d+)?$", re.IGNORECASE)
_REPLACEMENT_CHAR = "\ufffd"
_NUMBERED_KINDS = ("article", "clause", "point")
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


@dataclass(frozen=True)
class ValidationIssue:
    severity: IssueSeverity
    code: str
    message: str
    location: str | None = None
    source_refs: tuple[str, ...] = ()


@dataclass
class NumberedNode:
    kind: str
    number: str
    location: str | None = None
    children: list["NumberedNode"] = field(default_factory=list)
    in_quote: bool = False
    quoted_roots: list["NumberedNode"] = field(default_factory=list)
    source_refs: tuple[str, ...] = ()


def make_issue(
    severity: IssueSeverity,
    code: str,
    message: str,
    location: str | None = None,
    source_refs: Iterable[str] = (),
) -> ValidationIssue:
    return ValidationIssue(
        severity=severity,
        code=code,
        message=message,
        location=location,
        source_refs=tuple(dict.fromkeys(str(ref) for ref in source_refs if ref)),
    )


def _norm_text(value: str) -> str:
    return unicodedata.normalize("NFC", value).strip().casefold()


def next_point_letter(letter: str) -> str | None:
    key = _norm_text(letter)
    if key not in POINT_LETTERS:
        return None
    pos = POINT_LETTERS.index(key)
    return POINT_LETTERS[pos + 1] if pos + 1 < len(POINT_LETTERS) else None


def numeral_index(number: str) -> int | None:
    text = _norm_text(number)
    arabic = _ARABIC_RE.match(text)
    if arabic:
        return int(arabic.group(1))

    ordinal = _ORDINAL_RE.match(text)
    if ordinal:
        word = ordinal.group(1).casefold()
        return ORDINALS.index(word) + 1 if word in ORDINALS else None

    if not _ROMAN_RE.match(text):
        return None

    digits = [_ROMAN_VALUES[ch] for ch in text.upper()]
    total = 0
    for idx, val in enumerate(digits):
        is_subtractive = idx + 1 < len(digits) and val < digits[idx + 1]
        total += -val if is_subtractive else val
    return total


def _numeral_sort_key(number: str) -> SortKey | None:
    text = _norm_text(number)
    arabic = _ARABIC_RE.match(text)
    if arabic:
        base = int(arabic.group(1))
        letters = arabic.group(2) or ""
        tail = int(arabic.group(3)) if arabic.group(3) else 0
        ranks = tuple(
            (0, POINT_LETTERS.index(ch)) if ch in POINT_LETTERS else (1, ord(ch))
            for ch in letters
        )
        return (base, ranks, tail)
    base = numeral_index(text)
    return (base, (), 0) if base is not None else None


def letter_index(number: str) -> int | None:
    key = _point_sort_key(number)
    return key[0] if key is not None else None


def _point_sort_key(number: str) -> SortKey | None:
    text = _norm_text(number)
    match = _POINT_KEY_RE.match(text)
    if not match:
        return None
    base = match.group(1)
    if base not in POINT_LETTERS:
        return None
    tail = int(match.group(2)) if match.group(2) else 0
    return (POINT_LETTERS.index(base) + 1, (), tail)


def _is_suffixed_repeat(previous: int | None, current: int, node: NumberedNode) -> bool:
    if previous is None or previous != current:
        return False
    if node.kind in ("article", "clause"):
        return bool(_SUFFIX_RE.search(_norm_text(node.number)))
    if node.kind == "point":
        return bool(re.search(r"\d+$", _norm_text(node.number)))
    return False


def check_sequence(
    nodes: Iterable[NumberedNode],
    to_index: Callable[[str], int | None],
    *,
    is_amendment: bool = False,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    previous: int | None = None
    previous_key: SortKey | None = None
    previous_label: str | None = None
    seen_keys: set[SortKey] = set()

    if to_index is letter_index:
        to_sort_key: Callable[[str], SortKey | None] = _point_sort_key
    elif to_index is numeral_index:
        to_sort_key = _numeral_sort_key
    else:
        to_sort_key = lambda value: (idx, (), 0) if (idx := to_index(value)) is not None else None

    for node in nodes:
        current = to_index(node.number)
        current_key = to_sort_key(node.number)
        if current is None or current_key is None:
            issues.append(
                make_issue(
                    "ERROR",
                    "INVALID_NUMBER",
                    f'{node.kind} number "{node.number}" is not recognised',
                    node.location,
                    node.source_refs,
                )
            )
            continue

        is_restart = (
            node.kind == "article"
            and previous is not None
            and previous != 1
            and current_key == (1, (), 0)
            and not node.in_quote
        )
        if is_restart:
            issues.append(
                make_issue(
                    "WARNING",
                    "NUMBERING_RESTART",
                    f"{node.kind} {node.number} follows {previous_label or previous}; expected {previous + 1}",
                    node.location,
                    node.source_refs,
                )
            )
            seen_keys = {current_key}
            previous = current
            previous_key = current_key
            previous_label = node.number.strip()
            continue

        if current_key in seen_keys:
            issues.append(
                make_issue(
                    "ERROR",
                    "DUPLICATE_NUMBER",
                    f"{node.kind} {node.number} duplicates an earlier label in this sequence",
                    node.location,
                    node.source_refs,
                )
            )
            continue

        if previous is not None and current == previous and previous_key is not None and current_key < previous_key:
            issues.append(
                make_issue(
                    "ERROR",
                    "NUMBERING_OUT_OF_ORDER",
                    f"{node.kind} {node.number} is out of order after {previous_label or previous}",
                    node.location,
                    node.source_refs,
                )
            )
            seen_keys.add(current_key)
            continue

        suffixed_repeat = _is_suffixed_repeat(previous, current, node)
        expected = 1 if previous is None else previous + 1

        if current != expected and not suffixed_repeat:
            if node.in_quote or (is_amendment and node.kind in _NUMBERED_KINDS and current > expected):
                severity: IssueSeverity = "WARNING"
                code = "QUOTED_NON_CONTIGUOUS" if node.in_quote else "NUMBERING_GAP_AMENDMENT"
            else:
                severity = "ERROR"
                code = "NUMBERING_GAP"
            if not node.in_quote:
                issues.append(
                    make_issue(
                        severity,
                        code,
                        f"{node.kind} {node.number} follows {previous if previous is not None else 'nothing'}; expected {expected}",
                        node.location,
                        node.source_refs,
                    )
                )

        seen_keys.add(current_key)
        previous = current
        previous_key = current_key
        previous_label = node.number.strip()

    return issues


def check_numbering(root: NumberedNode, *, is_amendment: bool = False) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    articles: list[NumberedNode] = []

    def visit(node: NumberedNode) -> None:
        for quoted_root in node.quoted_roots:
            issues.extend(check_numbering(quoted_root, is_amendment=is_amendment))

        for kind in ("clause", "point"):
            siblings = [child for child in node.children if child.kind == kind]
            if siblings:
                to_index = letter_index if kind == "point" else numeral_index
                issues.extend(check_sequence(siblings, to_index, is_amendment=is_amendment))

        for child in node.children:
            if child.kind == "quotation":
                if child.children:
                    quoted_child_root = NumberedNode(
                        kind="quoted_document",
                        number="1",
                        location=child.location,
                        children=child.children,
                        in_quote=True,
                        source_refs=child.source_refs,
                    )
                    issues.extend(check_numbering(quoted_child_root, is_amendment=is_amendment))
                for quoted_root in child.quoted_roots:
                    issues.extend(check_numbering(quoted_root, is_amendment=is_amendment))
                continue

            if child.kind == "article":
                articles.append(child)
            visit(child)

    visit(root)
    if articles:
        issues.extend(check_sequence(articles, numeral_index, is_amendment=is_amendment))
    return issues


def check_docx_coverage(
    source_blocks: Iterable[dict[str, Any]],
    *,
    expected_block_count: int | None = None,
) -> list[ValidationIssue]:
    """Check parsed DOCX source_blocks for unreadable text, mojibake, or missing blocks."""
    issues: list[ValidationIssue] = []
    blocks = list(source_blocks)

    if not blocks:
        issues.append(make_issue("ERROR", "DOCUMENT_EMPTY", "Parsed DOCX contains no source blocks", None))
        return issues

    if expected_block_count is not None and len(blocks) < expected_block_count:
        issues.append(
            make_issue(
                "WARNING",
                "BLOCK_COUNT_MISMATCH",
                f"Parser produced {len(blocks)} blocks, fewer than {expected_block_count} raw DOCX blocks",
                None,
            )
        )

    for idx, block in enumerate(blocks, start=1):
        ref = str(block.get("source_ref") or f"block:{idx}")
        text = str(block.get("text") or "")
        quality = str(block.get("quality") or "GOOD").upper()

        if quality != "GOOD":
            issues.append(make_issue("ERROR", f"BLOCK_{quality}", f"Block {ref} is marked {quality}", ref, (ref,)))
        elif _REPLACEMENT_CHAR in text:
            issues.append(
                make_issue(
                    "WARNING",
                    "UNREADABLE_CHAR",
                    f"Block {ref} contains replacement characters (mojibake)",
                    ref,
                    (ref,),
                )
            )
        elif not text.strip() and block.get("is_blank") is False:
            issues.append(
                make_issue("WARNING", "EMPTY_CONTENT_BLOCK", f"Block {ref} has no readable text", ref, (ref,))
            )

    return issues


_KIND_MAP = {
    "ARTICLE": "article",
    "CLAUSE": "clause",
    "POINT": "point",
}
_LABEL_NUM_RE = re.compile(
    rf"^(?:Điều|Khoản|Điểm|Chương|Mục)?\s*(\d+(?:[{_SUFFIX_LETTERS}]+\d*)?|[{_SUFFIX_LETTERS}]+\d*|thứ\s+[^\W\d_]+|[IVXLC]+)[\s.:)]*$",
    re.IGNORECASE,
)


def _extract_node_number(kind: str, label: str) -> str:
    text = (label or "").strip()
    match = _LABEL_NUM_RE.match(text)
    if match:
        return match.group(1)
    parts = re.sub(r"^(?:Điều|Khoản|Điểm|Chương|Mục)\s+", "", text, flags=re.IGNORECASE).strip()
    return parts.rstrip(".:)")


def _quoted_structure_to_roots(
    quoted_structure: Any,
    *,
    parent_location: str | None = None,
    parent_refs: tuple[str, ...] = (),
) -> list[NumberedNode]:
    if not quoted_structure:
        return []
    if isinstance(quoted_structure, list):
        items = [item for item in quoted_structure if isinstance(item, dict)]
        if not items:
            return []
        return [
            NumberedNode(
                kind="quoted_document",
                number="1",
                location=parent_location,
                children=[_dict_to_numbered_node(item, default_in_quote=True) for item in items],
                in_quote=True,
                source_refs=parent_refs,
            )
        ]
    if isinstance(quoted_structure, dict):
        qs_location = str(quoted_structure.get("node_id") or "") or parent_location
        raw_refs = quoted_structure.get("source_refs") or ()
        qs_refs = tuple(str(ref) for ref in raw_refs if ref) if isinstance(raw_refs, (list, tuple)) else parent_refs
        raw_kind = str(quoted_structure.get("kind") or "").upper()
        if raw_kind in _KIND_MAP:
            return [
                NumberedNode(
                    kind="quoted_document",
                    number="1",
                    location=qs_location,
                    children=[_dict_to_numbered_node(quoted_structure, default_in_quote=True)],
                    in_quote=True,
                    source_refs=qs_refs,
                )
            ]
        raw_children = quoted_structure.get("children")
        if raw_children is None:
            raw_children = quoted_structure.get("articles")
        children = [
            _dict_to_numbered_node(child, default_in_quote=True)
            for child in (raw_children or [])
            if isinstance(child, dict)
        ]
        nested_roots = _quoted_structure_to_roots(
            quoted_structure.get("quoted_structure"),
            parent_location=qs_location,
            parent_refs=qs_refs,
        )
        if not children and not nested_roots:
            return []
        return [
            NumberedNode(
                kind="quoted_document",
                number="1",
                location=qs_location,
                children=children,
                in_quote=True,
                quoted_roots=nested_roots,
                source_refs=qs_refs,
            )
        ]
    return []


def _dict_to_numbered_node(node: dict[str, Any], *, default_in_quote: bool = False) -> NumberedNode:
    raw_kind = str(node.get("kind") or "").upper()
    kind = _KIND_MAP.get(raw_kind, raw_kind.lower() or "unknown")
    label = str(node.get("label") or "")
    number = _extract_node_number(kind, label) if kind in _NUMBERED_KINDS else ""
    location = str(node.get("node_id") or "") or None
    raw_refs = node.get("source_refs") or ()
    source_refs = tuple(str(ref) for ref in raw_refs if ref) if isinstance(raw_refs, (list, tuple)) else ()
    in_quote = True if kind == "quotation" else _infer_in_quote(node, default_in_quote=default_in_quote)
    children = [
        _dict_to_numbered_node(child, default_in_quote=in_quote)
        for child in (node.get("children") or [])
        if isinstance(child, dict)
    ]
    quoted_roots = _quoted_structure_to_roots(
        node.get("quoted_structure"),
        parent_location=location,
        parent_refs=source_refs,
    )
    return NumberedNode(
        kind=kind,
        number=number,
        location=location,
        children=children,
        in_quote=in_quote,
        quoted_roots=quoted_roots,
        source_refs=source_refs,
    )


def validate_parsed_document(
    parsed: dict[str, Any],
    *,
    is_amendment: bool = False,
    expected_block_count: int | None = None,
) -> dict[str, Any]:
    """Validate an output dict from legal_structure_parser.parse_docx()."""
    root = NumberedNode(
        kind="document",
        number="1",
        location=str(parsed.get("document_id") or "") or None,
        children=[
            _dict_to_numbered_node(article)
            for article in (parsed.get("articles") or [])
            if isinstance(article, dict)
        ],
    )
    issues = [
        *check_docx_coverage(parsed.get("source_blocks") or [], expected_block_count=expected_block_count),
        *check_numbering(root, is_amendment=is_amendment),
    ]
    error_count = sum(1 for item in issues if item.severity == "ERROR")
    warning_count = sum(1 for item in issues if item.severity == "WARNING")
    return {
        "document_id": parsed.get("document_id"),
        "filename": parsed.get("filename"),
        "valid": error_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "issues": [
            {
                "severity": item.severity,
                "code": item.code,
                "message": item.message,
                "location": item.location,
                "source_refs": list(item.source_refs),
            }
            for item in issues
        ],
    }


def _xml_visible_text(element: ET.Element) -> str:
    out: list[str] = []

    def visit(el: ET.Element) -> None:
        if el.tag in (f"{_W_NS}del", f"{_W_NS}moveFrom"):
            return
        if el.tag == f"{_W_NS}t":
            out.append(el.text or "")
        elif el.tag == f"{_W_NS}tab":
            out.append("\t")
        elif el.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            out.append("\n")
        else:
            for child in el:
                visit(child)

    visit(element)
    return "".join(out)


def count_raw_docx_blocks(path: str | Path) -> int | None:
    """Count DOCX blocks matching legal_structure_parser._read_docx (including w:sdt)."""
    docx_path = Path(path)
    if not docx_path.is_file() or docx_path.suffix.lower() != ".docx":
        return None
    try:
        with zipfile.ZipFile(docx_path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError, OSError):
        return None
    body = root.find(f"{_W_NS}body")
    if body is None:
        return 0

    def count_children(parent: ET.Element) -> int:
        total = 0
        for child in parent:
            if child.tag in (f"{_W_NS}p", f"{_W_NS}tbl"):
                total += 1
            elif child.tag == f"{_W_NS}sdt":
                content = child.find(f"{_W_NS}sdtContent")
                if content is not None:
                    total += count_children(content)
            elif child.tag != f"{_W_NS}sectPr":
                if _xml_visible_text(child).strip():
                    total += 1
        return total

    return count_children(body)


def _infer_in_quote(node: dict[str, Any], *, default_in_quote: bool = False) -> bool:
    for key in ("in_quote", "quoted", "is_quoted"):
        if key in node:
            return bool(node[key])
    if default_in_quote:
        return True
    segments = node.get("segments") or []
    if any(
        isinstance(seg, dict) and (seg.get("in_quote") or seg.get("quoted") or seg.get("is_quoted"))
        for seg in segments
    ):
        return True
    heading = str(node.get("heading") or "").lstrip()
    label = str(node.get("label") or "").lstrip()
    return label.startswith(("“", '"')) or heading.startswith(("“", '"'))
