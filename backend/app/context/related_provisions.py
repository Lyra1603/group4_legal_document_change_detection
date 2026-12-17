"""Find source-verified dependencies on the part of V1 changed by one S instruction."""
from collections import defaultdict
from functools import cache
from hashlib import sha256
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .civil_semantic_graph import sets_registration_event, verify_change
from .document_graph import CORPUS_DIR, _CITATION, _CITES, _number
from ..document_processing.document_adapter import adapt_documents
from ..document_processing.parser.legal_structure_parser import parse_docx


_LABEL = r'\d+[a-zđ]?'
_LINKED_UNIT = re.compile(
    rf'^Điều (?P<article>{_LABEL})(?: / khoản (?P<clause>{_LABEL}))?'
    r'(?: / điểm (?P<point>[a-zđ]))?(?: · block:\d+ · ký tự \d+:\d+)?$', re.I,
)
_CITED_UNIT = re.compile(
    rf'(?:(?:điểm\s+(?P<point>[a-zđ])\s+)?khoản\s+(?P<clause>{_LABEL})\s+)?'
    rf'Điều\s+(?P<article>{_LABEL})(?:\s+của)?\s*', re.I,
)
_UNCERTAIN_CITATION = re.compile(
    r'\b(?:không|chưa|ngoại trừ|trừ|thay cho|thay vì)\b[^.!?;]*$', re.I,
)
_LOCATOR_FIELDS = ('article', 'clause', 'point')


def _key(item):
    return tuple(str(item[field]).casefold() if item.get(field) is not None else None
                 for field in _LOCATOR_FIELDS)


def _location(key):
    return dict(zip(_LOCATOR_FIELDS, key))


def _contains(parent, child):
    return all(outer is None or outer == inner for outer, inner in zip(parent, child))


def _structured_segments(tree):
    """Index the source spans that belong to an unquoted provision in the main text."""
    result = defaultdict(list)

    def walk(node, key):
        kind = node['kind']
        if kind in {'QUOTATION', 'QUOTED_CONTENT'}:
            return
        if kind == 'ARTICLE':
            key = (node['label'], None, None)
        elif kind == 'CLAUSE':
            key = (key[0], node['label'], None)
        elif kind == 'POINT':
            key = (*key[:2], node['label'])
        for span in node['segments']:
            result[span['source_ref']].append((key, span['start'], span['end']))
        for child in node['children']:
            walk(child, key)

    for article in tree['articles']:
        walk(article, (None, None, None))
    return result


def _citation_span(text, number):
    """Accept one affirmative citation with one explicit, contiguous provision path."""
    mentions = list(_CITATION.finditer(text))
    if len(mentions) != 1 or _number(mentions[0]['number']) != number:
        return None
    mention = mentions[0]
    cues = list(_CITES.finditer(text, 0, mention.start()))
    if not cues:
        return None
    cue = cues[-1]
    if _UNCERTAIN_CITATION.search(text[:cue.start()]):
        return None
    tail = text[cue.end():mention.start()]
    citation = _CITED_UNIT.fullmatch(tail.strip())
    if citation is None:
        return None
    if re.search(r'\b(?:Phụ lục|Tiểu mục|Mục|Mẫu số)\b', text[mention.end():], re.I):
        return None
    start, end = cue.start(), mention.end()
    for quote in re.finditer(r'“[^”]*(?:”|$)|"[^"]*(?:"|$)', text):
        if quote.start() < end and start < quote.end():
            return None
    return _key(citation.groupdict()), start, end


def _touched(before, changes, quote, start=0, end=None):
    """Require a unique alignment in before and a substantive edit inside that span."""
    offset = before.find(quote)
    if not quote or offset < 0 or before.find(quote, offset + 1) >= 0:
        return False
    left, right = offset + start, offset + (len(quote) if end is None else end)
    for change in changes:
        old, new = change['old_start'], change['old_end']
        substantive = (re.sub(r'\W+', '', change['old_text']).casefold()
                       != re.sub(r'\W+', '', change['new_text']).casefold())
        if substantive and (max(left, old) < min(right, new) or (old == new and left < old < right)):
            return True
    return False


def _usable_change(result):
    item = result['amendment']
    diff = result.get('text_diff')
    return bool(item['applicability'] == 'APPLIES' and diff and diff['changes'])


def analyze_related_provisions(graph, root, number, report, bindings, instructions):
    """Verify which provisions use a changed V1 clause or a changed semantic premise."""
    if graph.summary.get('snapshot_status') != 'MATCHED':
        return dict(state='NOT_RUN', items=[], issues=['Chưa xác minh được phiên bản kho của đồ thị.'])
    snapshot = graph.summary['corpus_snapshot_id']
    digest = bindings['v1']['content_sha256']
    matches = [node for node in graph.nodes.values()
               if node.get('number') == number and (node.get('version') or {}).get('snapshot_sha256') == digest]
    if len(matches) != 1:
        return dict(state='PARTIAL', items=[], snapshot_id=snapshot,
                    issues=['Không có đúng một văn bản V1 khớp số hiệu và bản chụp trong đồ thị.'])
    base_id = matches[0]['id']
    corpus = (root / CORPUS_DIR).resolve()
    items, references, issues = [], [], []
    if graph.summary.get('semantic_data_status') not in {'PILOT', 'CORPUS_RULES'}:
        issues.append('Chưa có đầy đủ cạnh ngữ nghĩa đã xác minh. Đã xét các cạnh dẫn chiếu đủ dữ liệu.')
    if graph.summary.get('semantic_data_status') == 'PILOT':
        issues.append('Quan hệ ngữ nghĩa chỉ được xét trong phạm vi ca pilot đã nạp.')

    @cache
    def read_source(node_id):
        node = graph.nodes[node_id]
        path = (root / node['source']['path']).resolve()
        expected = node['version']['snapshot_sha256']
        if not expected or not path.is_relative_to(corpus) or sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('SOURCE_SNAPSHOT_MISMATCH')
        tree = parse_docx(path, document_id=node_id)
        units = adapt_documents([tree]).units[node_id]
        blocks = {row['source_ref']: row['text'] for row in tree['source_blocks']}
        return node, blocks, units, _structured_segments(tree)

    def verified_evidence(evidence):
        node_id = evidence['document_id']
        node, blocks, units, _ = read_source(node_id)
        quote = evidence['quote']
        ref, = evidence['source_refs']
        block = blocks[ref]
        start, end = evidence['start'], evidence['end']
        key = _key(evidence)
        if (len(units.get(key, [])) != 1 or ref not in units[key][0]['source_refs']
                or evidence['version_sha256'] != node['version']['snapshot_sha256']
                or not (0 <= start < end <= len(block)) or block[start:end] != quote):
            raise ValueError('SOURCE_EVIDENCE_MISMATCH')
        return dict(evidence, document_number=node['number'], number=node['number'], source_text=block)

    def direct_citations(edge):
        node_id = edge['source_id']
        node, blocks, units, segments = read_source(node_id)
        for evidence in edge['evidence']:
            ref, = evidence['source_refs']
            text = blocks[ref]
            if evidence['document_id'] != node_id or evidence['quote'] != text:
                raise ValueError('CITATION_EVIDENCE_MISMATCH')
            parsed = _citation_span(text, number)
            if not parsed:
                continue
            target_key, start, end = parsed
            owners = [(key, lower, upper) for key, lower, upper in segments.get(ref, [])
                      if lower <= start < end <= upper]
            if len(owners) != 1:
                continue
            key, _, _ = owners[0]
            if len(units.get(key, [])) != 1:
                continue
            yield target_key, dict(
                document_id=node_id, document_number=node['number'], number=node['number'], source_ref=ref,
                version_sha256=node['version']['snapshot_sha256'], **_location(key),
                source_refs=[ref], quote=text[start:end], source_text=text, start=start, end=end,
            )

    source_errors = (OSError, KeyError, TypeError, ValueError, ParseError, BadZipFile)
    try:
        _, _, base_units, _ = read_source(base_id)
    except source_errors:
        return dict(state='PARTIAL', items=[], snapshot_id=snapshot,
                    issues=[*issues, 'Không đọc hoặc xác minh lại được nguồn V1 trong đồ thị.'])

    candidates = []
    for edge in graph.incident.get(base_id, ()):
        try:
            if edge['relation'] == 'CITES' and edge['target_id'] == base_id and edge.get('scope'):
                candidates.extend((edge, key, None, evidence, []) for key, evidence in direct_citations(edge))
            elif edge['relation'] == 'SEMANTIC' and edge.get('status') == 'SUPPORTED':
                first, second, *conditions = map(verified_evidence, edge['evidence'])
                if {first['document_id'], second['document_id']} != {edge['source_id'], edge['target_id']}:
                    raise ValueError('SEMANTIC_EDGE_ENDPOINT_MISMATCH')
                amended, related = (first, second) if first['document_id'] == base_id else (second, first)
                amended_role = (amended.get('semantic_role') or {}).get('code', '')
                related_role = (related.get('semantic_role') or {}).get('code', '')
                forward = sets_registration_event(amended_role) and related_role.startswith('uses_')
                reference = amended_role.startswith('uses_') and sets_registration_event(related_role)
                if forward or reference:
                    candidates.append((edge, _key(amended), amended, related, conditions))
        except source_errors:
            issues.append(f'Không đối chiếu được vị trí hoặc đoạn nguồn của cạnh {edge["id"]}.')

    rules = {edge['id']: edge for edge in graph.rule_edges
             if base_id in (edge['source_id'], edge['target_id'])}
    seen = set()
    for result in report['results']:
        item = result['amendment']
        instruction = instructions.get(tuple(item['instruction']['source_refs']))
        if instruction is None or item['applicability'] == 'OTHER_DOCUMENT':
            continue
        if not _usable_change(result):
            if result.get('text_diff') is None:
                message = 'Chưa có đối chiếu trước và sau cho một số vị trí bị sửa.'
                if message not in issues:
                    issues.append(message)
            continue
        locator = _LINKED_UNIT.fullmatch(item['target_locator'])
        changed_key = _key(locator.groupdict()) if locator else None
        before = item['before_text'] or ''
        changes = result['text_diff']['changes']
        if changed_key is None or len(base_units.get(changed_key, [])) != 1 or len(item['target_unit_ids']) != 1:
            message = 'Có thao tác chưa phân giải được tới một vị trí có trong bản chụp V1.'
            if message not in issues:
                issues.append(message)
            continue
        changed_unit = base_units[changed_key][0]
        original = next((e for e in item['evidence'] if e['document_id'] == 'v1'
                         and e['quote'] == before
                         and set(e['source_refs']) <= set(changed_unit['source_refs'])), None)
        if not original:
            issues.append(f'Chưa đối chiếu được đoạn trước sửa tại {item["target_locator"]}.')
            continue
        for edge, dependent_key, dependency, related, conditions in candidates:
            if not _contains(changed_key, dependent_key) or len(base_units.get(dependent_key, [])) != 1:
                continue
            unit = base_units[dependent_key][0]
            assessment_fields = {}
            impact_status, impact_basis = 'NOT_ASSESSED', 'NO_RULE_FOR_RELATION'
            reference_only = False
            if dependency:
                role = dependency['semantic_role']
                start, end = (role[field] - dependency['start'] for field in ('start', 'end'))
                if not _touched(before, changes, dependency['quote'], start, end):
                    continue
                reference_only = not sets_registration_event(role['code'])
                reason = ('Quy định xác định mốc là căn cứ để đối chiếu với phần sử dụng mốc vừa thay đổi.'
                          if reference_only else edge['explanation'])
                if rule := rules.get(edge['id']):
                    assessment = verify_change(rule, dict(
                        target_id=base_id, target_version_sha256=digest, **_location(changed_key),
                        applicability='APPLIES', operation=item['operation'], before_text=before,
                        after_text=item['after_text'] or '', text_diff=result['text_diff'],
                    ))
                    if assessment['status'] == 'NO_IMPACT_SHOWN':
                        continue
                    reason += ' ' + assessment['reason']
                    impact_status = assessment['status']
                    assessment_fields = {field: assessment[field] for field in
                                         ('role_before', 'role_after', 'changed_regions', 'limits')
                                         if field in assessment}
            else:
                if dependent_key == changed_key:
                    unit_quote = before
                else:
                    unit_quote = unit['content']
                if not _touched(before, changes, unit_quote):
                    continue
                dependency = dict(document_id=base_id, document_number=number, number=number, version_sha256=digest,
                                  **_location(dependent_key), source_refs=unit['source_refs'], quote=unit['content'])
                reason = ('Quy định liên quan dẫn chiếu trực tiếp đến đơn vị có nội dung vừa thay đổi. '
                          'Loại quan hệ này chưa có quy tắc đánh giá tác động nên chưa kết luận được, '
                          'cần người rà soát mở quy định liên quan.')
            identity = item['amendment_id'], edge['id'], tuple(related['source_refs']), related['start']
            if identity in seen:
                continue
            seen.add(identity)
            impact_basis = ('REFERENCE_ONLY' if reference_only else
                            'RULE_VERIFIED' if impact_status != 'NOT_ASSESSED' else impact_basis)
            destination = references if reference_only else items
            destination.append(dict(
                id=f'{number}:{item["amendment_id"]}:{edge["id"]}:{related["start"]}',
                target_id=number, amendment_id=item['amendment_id'], edge_id=edge['id'],
                target_locator=item['target_locator'], relation_type=edge['relation'],
                relation_status='SUPPORTED', status='NEEDS_REVIEW', review_status='NEEDS_REVIEW',
                impact_status=impact_status, impact_basis=impact_basis,
                rule_id=edge.get('rule_id'), reference_only=reference_only,
                reason=reason, instruction=instruction, after_evidence=[
                    e for e in item['evidence'] if e['document_id'] == 's'
                    and e != item['instruction'] and e['source_refs'] != [instruction.get('scope_ref')]
                ], amendment_source=bindings['s'],
                changed_provision=dict(original, document_id=base_id, document_number=number,
                                       **_location(changed_key), version_sha256=digest),
                dependency=dependency, amended_provision=dependency,
                related_provision=related, context_evidence=conditions,
                text_diff=result['text_diff'], before_text=before, after_text=item['after_text'],
                **assessment_fields,
            ))
    return dict(state='PARTIAL' if issues else 'COMPLETE', items=items, references=references,
                issues=list(dict.fromkeys(issues)), snapshot_id=snapshot)
