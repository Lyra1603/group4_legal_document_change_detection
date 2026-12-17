"""Decide the civil-law scope of S for each target it amends, with catalog evidence.

Scope is read per target, not per document: an S whose title covers several
fields may still amend one civil-law document, and that target has to be
analysed while the others are named with a reason.

Evidence comes only from the civil catalog (`ung_vien_dan_su.csv`). The catalog
used to find V1 also holds the demo fixture and manifest files, which say
nothing about the field of law, so they are never counted here. A document
number alone is not identity either: when several civil rows share the number
and the instruction does not tell them apart, or when the row contradicts the
issuer or date cited in S, the target stays "cần rà soát".
The check never claims a document is outside civil law, because the catalog is
not complete.
"""
import csv
from functools import lru_cache

from .document_processing.document_number import normalize_document_number
from .document_processing.target_lookup import CIVIL_CATALOG_REL, identity_conflict

SCOPE_LIMITS = (
    "Căn cứ phạm vi chỉ dựa trên danh mục kho dân sự đang dùng; danh mục chưa đủ "
    "nên một đích không có trong danh mục cũng không bị kết luận là ngoài luật dân sự.",
)
CIVIL_ORIGIN = "CIVIL_CORPUS"


def _row_number(row):
    for key in ("resolved_document_number", "so_ky_hieu"):
        value = (row.get(key) or "").strip()
        if value:
            try:
                return normalize_document_number(value)
            except ValueError:
                continue
    return None


def read_civil_metadata(path):
    """Index the civil catalog by document number, including rows without a DOCX."""
    index = {}
    if not path.is_file():
        return index
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            number = _row_number(row)
            if number:
                index.setdefault(number, []).append({
                    "catalog_id": (row.get("id") or "").strip(),
                    "title": (row.get("title") or "").strip(),
                    "field_label": (row.get("linh_vuc") or "").strip(),
                    "sector": (row.get("nganh") or "").strip(),
                    "issuing_body": (row.get("co_quan_ban_hanh") or "").strip(),
                    "date": (row.get("ngay_ban_hanh") or "").strip(),
                    "has_file": (row.get("download_status") or "").strip() == "success",
                })
    return index


@lru_cache(maxsize=4)
def _cached_metadata(path, revision):
    return read_civil_metadata(path)


def civil_metadata(root):
    path = root / CIVIL_CATALOG_REL
    revision = (path.stat().st_mtime_ns, path.stat().st_size) if path.is_file() else None
    return _cached_metadata(path, revision)


def _catalog_view(number, row, entry=None):
    view = {"document_number": number, **row}
    if entry is not None:
        view["title"] = view["title"] or (getattr(entry, "title", "") or "")
    return view


def _row_for_entry(rows, entry):
    """Find the catalog row behind a candidate.

    Candidate.id is a hash, not the catalog id, but the civil loader writes the
    catalog id into the source URL, so that is what identifies the row.
    """
    source = str(getattr(entry, "source", "") or "")
    for row in rows:
        if row["catalog_id"] and f"ItemID={row['catalog_id']}" in source:
            return row
    return rows[0] if len(rows) == 1 else None


def _instruction_refs(instructions):
    return [ref for instruction in instructions or [] for ref in instruction.get("source_refs", [])]


def _field_note(row):
    field = (row or {}).get("field_label") or ""
    return f" Lĩnh vực theo danh mục: {field}." if field and field != "Chưa phân loại" else ""


def _target_scope(target, civil_entries, rows):
    number = target["document_number"]
    instructions = target.get("instructions")
    base = {"document_number": number, "instruction_refs": _instruction_refs(instructions),
            "instruction_quote": (instructions or [{}])[0].get("quote", ""),
            "catalog": None, "missing_v1": False}

    def review(reason):
        return {**base, "status": "NEEDS_REVIEW", "reason": reason}

    if not rows and not civil_entries:
        return review(f"{number} chưa có trong danh mục kho dân sự, nên chưa xác nhận đích này "
                      "thuộc phạm vi dân sự. Có thể nộp bản V1 của đích để đối chiếu.")

    compatible = {candidate.get("id") for candidate in target.get("candidates") or []}
    matched = [entry for entry in civil_entries if entry.id in compatible]
    if len(matched) > 1:
        return review(f"Có {len(matched)} bản {number} trong kho dân sự mà chỉ dẫn chưa phân biệt "
                      "được cơ quan ban hành hoặc ngày ban hành, nên chưa chốt được căn cứ phạm vi.")
    if len(matched) == 1:
        row = _row_for_entry(rows, matched[0]) or {}
        return {**base, "status": "IN_SCOPE",
                "reason": f"{number} có trong danh mục kho dân sự.{_field_note(row)}",
                "catalog": _catalog_view(number, row, matched[0]) if row else None}
    if civil_entries:
        return review(f"Kho dân sự có bản mang số hiệu {number} nhưng cơ quan ban hành hoặc ngày "
                      "ban hành không khớp chỉ dẫn của S, nên chưa dùng làm căn cứ phạm vi.")
    if len(rows) > 1:
        usable = [row for row in rows
                  if not identity_conflict(number, instructions, row["issuing_body"], row["date"])]
        if len(usable) != 1:
            return review(f"Danh mục dân sự có {len(rows)} bản ghi mang số hiệu {number} mà chỉ dẫn "
                          "chưa phân biệt được, nên chưa chốt được căn cứ phạm vi.")
        rows = usable
    row = rows[0]
    conflict = identity_conflict(number, instructions, row["issuing_body"], row["date"])
    if conflict:
        return review(f"Danh mục dân sự có bản ghi mang số hiệu {number} nhưng {conflict}, "
                      "nên chưa dùng làm căn cứ phạm vi.")
    return {**base, "status": "IN_SCOPE", "missing_v1": not row["has_file"],
            "reason": (f"{number} có trong danh mục kho dân sự.{_field_note(row)}"
                       + ("" if row["has_file"] else
                          " Kho chưa có bản DOCX của đích này nên cần nộp V1 để đối chiếu.")),
            "catalog": _catalog_view(number, row)}


def check_scope(amendment_number, lookup, entries, metadata):
    """Return the scope decision of the S report, target by target."""
    civil_by_number = {}
    for entry in entries:
        if getattr(entry, "origin", "") == CIVIL_ORIGIN:
            civil_by_number.setdefault(entry.number, []).append(entry)

    targets = [_target_scope(target, civil_by_number.get(target["document_number"], []),
                             metadata.get(target["document_number"], []))
               for target in lookup["targets"]]
    unresolved = [{
        "mentioned_numbers": item.get("mentioned_numbers", []),
        "instruction_refs": _instruction_refs([item["instruction"]]),
        "instruction_quote": item["instruction"].get("quote", ""),
        "status": "NEEDS_REVIEW",
        "reason": "Chưa xác định được văn bản đích của chỉ dẫn nên chưa xét được phạm vi.",
    } for item in lookup["unresolved"]]

    in_scope = [row for row in targets if row["status"] == "IN_SCOPE"]
    pending = [row for row in targets if row["status"] != "IN_SCOPE"]
    amendment_in_catalog = bool(amendment_number and metadata.get(amendment_number))

    if in_scope:
        status = "IN_SCOPE"
        reason = (f"{len(in_scope)}/{len(targets)} đích có căn cứ trong kho dân sự: "
                  + ", ".join(row["document_number"] for row in in_scope) + ".")
        if pending:
            reason += (" Các đích còn lại cần rà soát: "
                       + ", ".join(row["document_number"] for row in pending) + ".")
    elif amendment_in_catalog:
        status = "IN_SCOPE"
        reason = (f"Chính S ({amendment_number}) có trong danh mục kho dân sự, "
                  "nhưng chưa đích nào của S có căn cứ trong danh mục.")
    else:
        status = "NEEDS_REVIEW"
        named = sorted({row["document_number"] for row in pending}
                       | {number for row in unresolved for number in row["mentioned_numbers"]})
        reason = (f"Các văn bản S nhắc tới ({', '.join(named)}) đều chưa có căn cứ trong danh mục "
                  "kho dân sự, nên chưa xác nhận được S thuộc phạm vi luật dân sự."
                  if named else
                  "Chưa đọc được số hiệu văn bản nào từ S để đối chiếu với danh mục kho dân sự.")
    return {
        "status": status, "reason": reason,
        "amendment_number": amendment_number,
        "amendment_in_catalog": amendment_in_catalog,
        "targets": targets, "unresolved": unresolved,
        "targets_in_scope": len(in_scope), "targets_needing_review": len(pending),
        "limits": list(SCOPE_LIMITS),
    }


def scope_warnings(scope):
    if not scope:
        return []
    if scope["status"] != "IN_SCOPE":
        return [("S_SCOPE_NEEDS_REVIEW", scope["reason"])]
    if scope["targets_needing_review"] or scope["unresolved"]:
        return [("S_SCOPE_PARTIAL", scope["reason"])]
    return []
