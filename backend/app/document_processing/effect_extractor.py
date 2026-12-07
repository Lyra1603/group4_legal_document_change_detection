"""Conservative extraction of S's own execution/transition statements.

These are source excerpts requiring review, never an effective-version engine.
"""
import re
from copy import deepcopy

EXECUTION = re.compile(r'hiệu lực|thi hành|chuyển tiếp',re.I)
SELF_EFFECT = re.compile(r'^(?:\d+\.\s*)?(?:Thông tư|Nghị định|Luật|Bộ luật|Quyết định|Nghị quyết|Pháp lệnh|Văn bản)\s+này\s+(?:có\s+)?hiệu lực\b',re.I)
TRANSITION = re.compile(r'^(?:\d+\.\s*)?(?:Điều khoản|Quy định)\s+chuyển tiếp\s*[.:]?\s*$',re.I)
BOUNDARY = re.compile(r'^(?:\d+\.\s|Điều\s+\d+|PHỤ LỤC|Nơi nhận|KT\.|TM\.|BỘ TRƯỞNG)',re.I)

def extract_effect_info(parsed):
    tree=parsed.tree;blocks=tree['source_blocks'];quoted=set()
    def collect(node):
        if isinstance(node,dict):
            if node.get('kind') in {'QUOTATION','QUOTED_CONTENT'}:quoted.update(node.get('source_refs',[]))
            for value in node.values():collect(value)
        elif isinstance(node,list):
            for value in node:collect(value)
    collect(tree.get('articles',[]))
    effects=[];seen=set()
    for article in tree.get('articles',[]):
        heading=article.get('heading') or ''
        if not EXECUTION.search(heading) or re.search(r'sửa đổi|bổ sung|bãi bỏ',heading,re.I):continue
        refs=set(article.get('source_refs',[]))
        lines=[b for b in blocks if b['source_ref'] in refs and b['source_ref'] not in quoted]
        for i,block in enumerate(lines):
            text=block['text'].strip()
            is_transition=bool(TRANSITION.fullmatch(text))
            if not SELF_EFFECT.match(text) and not is_transition:continue
            selected=[block]
            if is_transition:
                for following in lines[i+1:]:
                    if BOUNDARY.match(following['text'].strip()):break
                    selected.append(following)
            key=tuple(b['source_ref'] for b in selected)
            if key in seen:continue
            seen.add(key);quote='\n'.join(b['text'] for b in selected)
            effects.append(dict(text=quote, scope='AMENDMENT_DOCUMENT',
                applies_to=('Điều khoản chuyển tiếp của S' if is_transition else 'Hiệu lực của chính văn bản S')+'; phạm vi áp dụng cho từng thao tác chưa xác minh.',
                evidence=[dict(document_id=parsed.document.document_id,source_refs=list(key),quote=quote)],
                needs_review=True,review_reason='Trích từ S; chưa xác minh lịch sử V1, ngoại lệ hiệu lực hoặc điều kiện áp dụng cho từng trường hợp.'))
    return deepcopy(effects)
