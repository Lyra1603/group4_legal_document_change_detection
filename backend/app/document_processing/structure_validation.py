"""Structural data quality validation for legal DOCX documents.

Ported from Group 7's legal-validation.ts and adapted for DOCX coverage
plus amendment document exceptions (e.g., Dieu 15a, khoan 6b, non-contiguous quotes).
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Literal

IssueSeverity = Literal["ERROR", "WARNING"]

POINT_LETTERS = "a b c d đ e g h i k l m n o p q r s t u v x y".split(" ")
ORDINALS = ["nhất", "hai", "ba", "tư", "năm", "sáu", "bảy", "tám", "chín", "mười"]
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}

_ARABIC_RE = re.compile(r"^(\d+)([a-zđ]\d*)?$", re.IGNORECASE)
_ORDINAL_RE = re.compile(r"^thứ\s+([^\W\d_]+)$", re.IGNORECASE)
_ROMAN_RE = re.compile(r"^[IVXLC]+$", re.IGNORECASE)
_SUFFIX_RE = re.compile(r"[a-zđ]\d*$", re.IGNORECASE)
_REPLACEMENT_CHAR = "\ufffd"


@dataclass(frozen=True)
class ValidationIssue:
    severity: IssueSeverity
    code: str
    message: str
    location: str | None = None


@dataclass
class NumberedNode:
    kind: str
    number: str
    location: str | None = None
    children: list["NumberedNode"] = field(default_factory=list)
    in_quote: bool = False


def make_issue(
    severity: IssueSeverity,
    code: str,
    message: str,
    location: str | None = None,
) -> ValidationIssue:
    return ValidationIssue(severity=severity, code=code, message=message, location=location)


def next_point_letter(letter: str) -> str | None:
    key = letter.casefold()
    if key not in POINT_LETTERS:
        return None
    pos = POINT_LETTERS.index(key)
    return POINT_LETTERS[pos + 1] if pos + 1 < len(POINT_LETTERS) else None


def numeral_index(number: str) -> int | None:
    text = number.strip()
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


def letter_index(number: str) -> int | None:
    text = number.strip().casefold()
    # Strip trailing numeric suffix used in amendments (e.g., a1, đ1)
    base = re.sub(r"\d+$", "", text)
    if base not in POINT_LETTERS:
        return None
    return POINT_LETTERS.index(base) + 1


def _is_suffixed_repeat(previous: int | None, current: int, node: NumberedNode) -> bool:
    if previous is None or previous != current:
        return False
    if node.kind in ("article", "clause"):
        return bool(_SUFFIX_RE.search(node.number.strip()))
    if node.kind == "point":
        return bool(re.search(r"\d+$", node.number.strip()))
    return False


def check_sequence(
    nodes: Iterable[NumberedNode],
    to_index: Callable[[str], int | None],
    *,
    is_amendment: bool = False,
) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    previous: int | None = None

    for node in nodes:
        current = to_index(node.number)
        if current is None:
            issues.append(
                make_issue(
                    "ERROR",
                    "INVALID_NUMBER",
                    f'{node.kind} number "{node.number}" is not recognised',
                    node.location,
                )
            )
            continue

        suffixed_repeat = _is_suffixed_repeat(previous, current, node)
        expected = 1 if previous is None else previous + 1

        if current != expected and not suffixed_repeat:
            # Skip strict gap errors inside intentionally non-contiguous quoted blocks
            if node.kind == "article" and previous is not None and current == 1 and not node.in_quote:
                severity: IssueSeverity = "WARNING"
                code = "NUMBERING_RESTART"
            elif node.in_quote or (is_amendment and node.kind in ("article", "clause", "point") and current > expected):
                severity = "WARNING"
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
                    )
                )

        previous = current

    return issues


def check_numbering(root: NumberedNode, *, is_amendment: bool = False) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    articles: list[NumberedNode] = []

    def visit(node: NumberedNode) -> None:
        child_kinds: list[str] = []
        for child in node.children:
            if child.kind not in child_kinds:
                child_kinds.append(child.kind)

        for kind in child_kinds:
            if kind == "article":
                continue
            siblings = [child for child in node.children if child.kind == kind]
            to_index = letter_index if kind == "point" else numeral_index
            issues.extend(check_sequence(siblings, to_index, is_amendment=is_amendment))

        for child in node.children:
            if child.kind == "article":
                articles.append(child)
            visit(child)

    visit(root)
    # Articles are numbered continuously across chapters and sections of one document.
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
            issues.append(make_issue("ERROR", f"BLOCK_{quality}", f"Block {ref} is marked {quality}", ref))
        elif _REPLACEMENT_CHAR in text:
            issues.append(
                make_issue("WARNING", "UNREADABLE_CHAR", f"Block {ref} contains replacement characters (mojibake)", ref)
            )
        elif not text.strip() and block.get("is_blank") is False:
            issues.append(
                make_issue("WARNING", "EMPTY_CONTENT_BLOCK", f"Block {ref} has no readable text", ref)
            )

    return issues


_KIND_MAP = {
    "ARTICLE": "article",
    "CLAUSE": "clause",
    "POINT": "point",
}
_LABEL_NUM_RE = re.compile(
    r"^(?:Điều|Khoản|Điểm|Chương|Mục)?\s*(\d+[a-zđ]\d*|\d+|[a-zđ]\d*|thứ\s+[^\W\d_]+|[IVXLC]+)[\s.:)]*$",
    re.IGNORECASE,
)


def _extract_node_number(kind: str, label: str) -> str:
    text = (label or "").strip()
    match = _LABEL_NUM_RE.match(text)
    if match:
        return match.group(1)
    # Fallback: take first token after keyword prefix
    parts = re.sub(r"^(?:Điều|Khoản|Điểm|Chương|Mục)\s+", "", text, flags=re.IGNORECASE).strip()
    return parts.rstrip(".:)")


def _dict_to_numbered_node(node: dict[str, Any], *, default_in_quote: bool = False) -> NumberedNode:
    raw_kind = str(node.get("kind") or "").upper()
    kind = _KIND_MAP.get(raw_kind, raw_kind.lower() or "unknown")
    label = str(node.get("label") or "")
    number = _extract_node_number(kind, label)
    location = str(node.get("node_id") or "") or None
    in_quote = _infer_in_quote(node, default_in_quote=default_in_quote)
    children = [
        _dict_to_numbered_node(child, default_in_quote=in_quote)
        for child in (node.get("children") or [])
        if isinstance(child, dict)
    ]
    return NumberedNode(kind=kind, number=number, location=location, children=children, in_quote=in_quote)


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
            }
            for item in issues
        ],
    }


_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def count_raw_docx_blocks(path: str | Path) -> int | None:
    """Count raw paragraph/table blocks inside word/document.xml before parser filtering."""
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
    return sum(1 for child in body if child.tag in (f"{_W_NS}p", f"{_W_NS}tbl"))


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
