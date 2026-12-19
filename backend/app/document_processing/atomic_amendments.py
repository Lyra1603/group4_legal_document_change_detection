"""Bounded source-bound planning for mixed clause commands and additions.

No inferred labels or source edits: unsupported grammar falls back to review.
"""
import re

LABEL = r'\d+[a-zđ]?'
LIST = rf'{LABEL}(?:\s*(?:,|và)\s*{LABEL})*'
ARTICLE_HEADING = re.compile(r'^[ \t]*Điều\s+(\d+[a-zđ]*)\s*[.:]', re.I | re.M)
ACTION = re.compile(r'\b(sửa đổi|bổ sung|bãi bỏ)\s+',re.I)

# Accept the observed spaced suffix ("Điều 12 a.") without changing source text.
ARTICLE_ADDITION_HEADING = re.compile(r'^[ \t]*Điều\s+(\d+)(?:[ \t]?([a-zđ]))?\s*[.:]', re.I | re.M)
IMPLICIT_ARTICLE_ADD = re.compile(rf'Bổ sung(?:\s+các)?\s+Điều\s+({LIST})\s+như sau\s*:', re.I)
EXPLICIT_ARTICLE_ADD = re.compile(rf'Bổ sung Điều\s+({LABEL})\s+(?:vào\s+)?sau Điều\s+({LABEL})\s*(?:như sau\s*)?:', re.I)


def plan_article_addition(text, quote):
    """Return (plans, issue) for the supported article-addition grammar."""
    explicit = EXPLICIT_ARTICLE_ADD.fullmatch(text)
    implicit = IMPLICIT_ARTICLE_ADD.fullmatch(text)
    if not (explicit or implicit):
        return None, None
    if explicit:
        new, anchor = (label.casefold() for label in explicit.groups())
        labels, anchors = [new], [anchor]
    else:
        labels = [label.casefold() for label in re.findall(LABEL, implicit[1], re.I)]
        anchors = [label[:-1] if not label[-1].isdigit() else None for label in labels]
    if not quote:
        return None, ('UNSUPPORTED_INSTRUCTION', 'Chưa có đoạn trích đóng/mở đầy đủ cho Điều bổ sung.')
    value = quote[0]
    headings = list(ARTICLE_ADDITION_HEADING.finditer(value))
    # An additional longer-suffixed heading is still a heading and must not pass unnoticed.
    all_starts = {m.start() for pattern in (ARTICLE_HEADING, ARTICLE_ADDITION_HEADING) for m in pattern.finditer(value)}
    if (not headings or headings[0].start() != 0 or len(all_starts) != len(headings)
            or len(labels) != len(set(labels))
            or [((m[1] or '') + (m[2] or '')).casefold() for m in headings] != labels):
        return None, ('QUOTED_TARGET_MISMATCH', 'Các nhãn Điều trong đoạn trích không khớp đúng thứ tự và phạm vi chỉ dẫn bổ sung.')
    if any(anchor is None or label == anchor for label, anchor in zip(labels, anchors)):
        return None, ('ADD_ANCHOR_NOT_UNIQUE', 'Chưa xác định duy nhất vị trí chèn Điều bổ sung trong V1.')
    bounds = [heading.start() for heading in headings] + [len(value)]
    return [('ADD', (label, None, None), (anchor, None, None),
             value[bounds[i]:bounds[i + 1]].rstrip() if i + 1 < len(labels)
             else value[bounds[i]:bounds[i + 1]])
            for i, (label, anchor) in enumerate(zip(labels, anchors))], None


def plan(text, quote):
    """Return atomic (operation, locator, anchor, payload) plans or None."""
    article_plans, issue = plan_article_addition(text, quote)
    if article_plans is not None or issue is not None:
        return article_plans
    # Limit to one explicit article and clause-level lists. Never split quoted
    # legal prose at commas or "và"; only parse the instruction itself.
    m=re.fullmatch(rf'(.+?)\s+Điều\s+({LABEL})\s*(?:như sau\s*:|\.)?',text,re.I)
    if not m:return None
    head,article=m.groups();matches=list(ACTION.finditer(head))
    if not matches or matches[0].start()!=0:return None
    specs=[]
    for i,match in enumerate(matches):
        end=matches[i+1].start() if i+1<len(matches) else len(head)
        tail=head[match.end():end].strip().rstrip(',').strip()
        tail=re.sub(r'\s+và$','',tail,flags=re.I).strip()
        labels=re.fullmatch(rf'(?:các\s+)?khoản\s+({LIST})',tail,re.I)
        if not labels:return None
        operation={'sửa đổi':'AMEND','bổ sung':'ADD','bãi bỏ':'REPEAL'}[match.group(1).casefold()]
        for label in re.findall(LABEL,labels.group(1),re.I):specs.append((operation,(article.casefold(),label.casefold(),None)))
    if not any(op in {'ADD','REPEAL'} for op,key in specs):return None
    if len({key for op,key in specs})!=len(specs):return None
    # Split at clause labels only. Point-level and nested lists are not covered.
    needed=[key[1] for op,key in specs if op!='REPEAL']
    payloads={}
    if needed:
        if not quote:return None
        value = quote[0]
        # The command names clauses, so an article heading would cross its scope.
        if ARTICLE_HEADING.search(value):
            return None
        starts=list(re.finditer(rf'(?m)^({LABEL})\.\s+',value,re.I))
        if not starts or starts[0].start()!=0:return None
        labels=[m.group(1).casefold() for m in starts]
        if len(labels)!=len(set(labels)) or set(labels)!=set(needed):return None
        for i,start in enumerate(starts):
            end=starts[i+1].start() if i+1<len(starts) else len(value)
            payloads[labels[i]]=value[start.start():end].rstrip()
    elif quote:return None
    return [(op,key,(key[0],None,None) if op=='ADD' else None,payloads.get(key[1])) for op,key in specs]


def link_plans(plans, *, instruction, applicability, document, identity_reason, units, quote, make_issue, next_id):
    items=[];warnings=[]
    for operation,key,anchor,payload in plans:
        aid=next_id(len(items));locator=' / '.join(x for x in [f'Điều {key[0]}',f'khoản {key[1]}' if key[1] else None] if x)
        item=dict(amendment_id=aid,operation=operation,instruction=instruction,target_document=document,
            target_locator=locator,target_unit_ids=[],applicability='UNRESOLVED',before_text=None,after_text=None,
            after_basis='UNRESOLVED',evidence=[instruction],effect_info=[],
            context=dict(general_context='',evidence=[],references=[]),needs_review=True,
            review_reason='Chưa xác minh đầy đủ ngữ cảnh và hiệu lực pháp lý.')
        reason=identity_reason
        if applicability!='APPLIES':item['applicability']=applicability
        else:
            targets=units.get(key,[])
            if operation=='ADD':
                anchors=units.get(anchor,[])
                if targets:reason=('ADD_TARGET_EXISTS','Đơn vị bổ sung đã tồn tại trong V1; cần kiểm tra phiên bản.')
                elif len(anchors)!=1:reason=('ADD_ANCHOR_NOT_UNIQUE','Chưa xác định duy nhất cấp cha hoặc vị trí chèn trong V1.')
                else:
                    parent=anchors[0]
                    if anchor[0]!=key[0]:item['target_locator']+=f' (sau Điều {anchor[0]})'
                    item.update(applicability='APPLIES',after_text=payload,after_basis='QUOTED')
                    item['evidence'].append(dict(document_id='v1',source_refs=parent['source_refs'],quote=parent['content']))
            elif len(targets)!=1:reason=('TARGET_NOT_UNIQUE','Không tìm thấy duy nhất đơn vị đích trong V1.')
            else:
                target=targets[0];item.update(applicability='APPLIES',target_unit_ids=[target['unit_id']],before_text=target['content'])
                item.update(after_text=payload,after_basis='ABSENT' if operation=='REPEAL' else 'QUOTED')
                item['evidence'].append(dict(document_id='v1',source_refs=target['source_refs'],quote=target['content']))
            if item['after_basis']=='QUOTED':item['evidence'].append(dict(document_id='s',source_refs=quote[1],quote=payload))
        if reason:item['review_reason']=reason[1]
        else:reason=('CONTEXT_NOT_CONFIRMED',item['review_reason'])
        warnings.append(make_issue(*reason,aid));items.append(item)
    return items,warnings
