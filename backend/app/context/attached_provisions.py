"""Read explicitly linked attached regulations without changing the shared parser."""
import re
from .civil_semantic_graph import extract_attributes
from ..document_processing.document_number import normalize_document_number
from ..document_processing.parser.legal_structure_parser import _Parser, _lines, _cut_at_annex

TITLE = re.compile(r"^(QUY ĐỊNH|QUY CHẾ|ĐIỀU LỆ)$", re.I)
LINK = re.compile(r"^\s*\(?\s*(?:Ban hành\s+)?[Kk]èm theo\b", re.I)
PARENT_KIND = re.compile(r"^(QUYẾT ĐỊNH|NGHỊ QUYẾT|NGHỊ ĐỊNH|THÔNG TƯ(?: LIÊN (?:TỊCH|NGÀNH|BỘ))?|LUẬT|BỘ LUẬT)\s*:?$", re.I)
LINK_DATE = re.compile(r"\s+ngày\s+(?=[0-9]+\s*(?:[/.-]|tháng\b))", re.I)
RULE_BASIS = "REF-4231-ARTICLE-63-4"


def link_document_number(text, kind_prefix):
    link = LINK.match(text)
    if link is None or (kind := kind_prefix.match(text, link.end())) is None:
        return None
    number = LINK_DATE.split(text[kind.end():], maxsplit=1)[0]
    number = re.sub(r"\)\s*\.?\s*$", "", number)
    try:
        return normalize_document_number(number)
    except ValueError:
        return None


def extract_attached_attributes(tree, document_id, parent_number):
    blocks = tree["source_blocks"]
    outside = {s["source_ref"] for s in tree.get("outside", []) if s["region"] == "AFTER_BODY"}
    if not outside or not tree["articles"]: return [], []
    first_ref=tree["articles"][0]["source_refs"][0]
    first_index=next(i for i,b in enumerate(blocks) if b["source_ref"]==first_ref)
    parent_kinds={m.group(1).upper() for b in blocks[:first_index] for line in b["text"].splitlines() if (m:=PARENT_KIND.fullmatch(line.strip()))}
    block_text={b["source_ref"]:b["text"] for b in blocks}
    def unquoted_parts(node):
        if node["kind"]=="QUOTATION": return []
        parts=list(node["segments"])
        for child in node["children"]: parts.extend(unquoted_parts(child))
        return parts
    parent_spans=[part for a in tree["articles"] for part in unquoted_parts(a)]
    headers = []
    depth = 0
    straight = False
    for i,b in enumerate(blocks):
        text = b["text"]
        quoted = depth > 0 or straight
        depth = max(0,depth+text.count("“")+text.count("«")-text.count("”")-text.count("»"))
        if text.count('"') % 2: straight = not straight
        if quoted or depth or straight or any(c in text for c in '“”"«»'): continue
        match = TITLE.fullmatch(text.strip()) if b["kind"] == "PARAGRAPH" and b["source_ref"] in outside else None
        if match:
            links = []
            for candidate in blocks[i+1:]:
                if candidate["kind"] != "PARAGRAPH": continue
                value=candidate["text"].strip()
                if any(c in value for c in '“”"«»'): break
                if TITLE.fullmatch(value) or re.match(r"^(?:Điều\s+\d+|Chương\b|Phần\b|Mục\b|Nơi nhận\s*:|PHỤ LỤC|TM\.|KT\.)",value,re.I): break
                if LINK.match(value): links.append(candidate)
            if links: headers.append((i,match.group(1).upper(),links))
    attributes,components = [],[]
    for index,(start,title,links) in enumerate(headers):
        component = dict(component_id=f"attachment:{blocks[start]['source_ref']}",title=title,header_source_ref=blocks[start]["source_ref"],parent_document_id=document_id,parent_number=parent_number,rule_id="ATTACHED_BODY_V1",rule_basis=RULE_BASIS,legal_version_verified=False,status="NEEDS_REVIEW")
        declaration = None
        declaration_pattern=re.compile(r"(?:ban hành|phê duyệt|kèm theo).{0,180}?"+re.escape(title),re.I)
        for span in parent_spans:
            text=block_text[span["source_ref"]][span["start"]:span["end"]]
            found=declaration_pattern.search(text)
            if found:
                declaration=dict(source_ref=span["source_ref"],start=span["start"]+found.start(),end=span["start"]+found.end(),quote=found.group())
                break
        matches = []
        if parent_number and len(parent_kinds) == 1:
            parent_kind = next(iter(parent_kinds))
            component["parent_type"] = parent_kind
            kind_pattern = r"\s+".join(re.escape(word) for word in parent_kind.split())
            kind_prefix = re.compile(rf"\s+{kind_pattern}\s+(?:số\b\s*[:：]?\s*)?", re.I)
            try:
                expected_number = normalize_document_number(parent_number)
            except ValueError:
                pass
            else:
                matches = [b for b in links if link_document_number(b["text"], kind_prefix) == expected_number]
        if not declaration or len(matches)!=1:
            component["reason"]="PARENT_DECLARATION_TYPE_OR_IDENTITY_UNVERIFIED"
            components.append(component);continue
        component["declaration_evidence"]=declaration
        link=matches[0]
        component["link_evidence"] = dict(source_ref=link["source_ref"],start=0,end=len(link["text"]),quote=link["text"])
        stop=headers[index+1][0] if index+1<len(headers) else len(blocks)
        body,_ = _cut_at_annex(blocks[start:stop])
        parser=_Parser(blocks,document_id)
        root,_ = parser.parse(_lines(body))
        parser.finish(root)
        attached_tree=dict(source_blocks=blocks,articles=[n for n in root["children"] if n["kind"]=="ARTICLE"])
        # No parent number: attached Article 6 must not receive the parent's semantic role.
        rows=list(extract_attributes(attached_tree,document_id,None))
        component["parser_warnings"]=sorted({w["code"] for w in parser.warnings})
        component["articles_count"]=len(attached_tree["articles"])
        component["attributes_count"]=len(rows)
        component["status"]="SOURCE_LINKED" if attached_tree["articles"] else "NEEDS_REVIEW"
        if not attached_tree["articles"]:component["reason"]="ATTACHED_STRUCTURE_UNSUPPORTED"
        for row in rows:
            attributes.append(dict(row,id=f"{document_id}:{component['component_id']}:{row['source_ref']}:{row['start']}:{row['end']}",component_id=component["component_id"],component_type="ATTACHED_REGULATION",extraction_scope="ATTACHED_BODY",structure_rule="ATTACHED_BODY_V1",rule_basis=RULE_BASIS,attachment_header_source_ref=component["header_source_ref"],attachment_declaration_evidence=declaration,attachment_link_evidence=component["link_evidence"]))
        components.append(component)
    return attributes,components
