"""Find source-verified dependencies on the part of V1 changed by one S instruction."""
from collections import defaultdict, namedtuple
from functools import cache
from hashlib import sha256
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .civil_semantic_graph import sets_registration_event, verify_change
from .document_graph import CORPUS_DIR, _CITATION, _CITES, _number
from ..document_processing.document_adapter import adapt_documents
from ..document_processing.parser.legal_structure_parser import parse_docx
from ..schemas.contracts import instruction_id


_LABEL = r'\d+[a-zđ]?'
_POINT_LABEL = r'(?:\d+\.\d+|[a-zđ]\d*)'
_LINKED_UNIT = re.compile(
    rf'^Điều (?P<article>{_LABEL})(?: / khoản (?P<clause>{_LABEL}))?'
    rf'(?: / điểm (?P<point>{_POINT_LABEL}))?(?: · block:\d+ · ký tự \d+:\d+)?$', re.I,
)
_CITED_UNIT = re.compile(
    rf'(?:(?:điểm\s+(?P<point>{_POINT_LABEL})\s+)?khoản\s+(?P<clause>{_LABEL})\s+)?'
    rf'Điều\s+(?P<article>{_LABEL})(?:\s+của)?\s*', re.I,
)
_NEGATION = r'(?:không|chưa|ngoại trừ|trừ|thay cho|thay vì)'
_UNCERTAIN_CITATION = re.compile(rf'\b{_NEGATION}\b[^.!?;]*$', re.I)
# A chương/mục citation never yields a conclusion, only a provision to review, so its
# negation window stops at the nearest clause boundary instead of the whole sentence.
_UNCERTAIN_CLAUSE = re.compile(rf'\b{_NEGATION}\b[^.!?;,]*$', re.I)
_LOCATOR_FIELDS = ('article', 'clause', 'point')
_SECTION_PART = re.compile(r'\b(?P<kind>Mục|Chương)\s+(?P<number>[IVXLCDM]+|\d+)\b', re.I)
_SECTION_FILLER = re.compile(r'(?:\s|[,;]|\bvà\b|\bcùng\b|\bcủa\b|\btại\b|\bở\b|\bthuộc\b)*', re.I)
_SECTION_LEAD = re.compile(r'[^0-9“”"]{0,40}')
_OTHER_UNIT = re.compile(r'\b(?:Điều|khoản|điểm|Phụ lục|Tiểu mục|Mẫu số)\b', re.I)
# Words that only introduce the citation, so a negation on the other side of the comma is
# still the one that governs it.
_CUE_FILLER = re.compile(
    r'(?:\s|\btheo\b|\bquy định\b|\bhướng dẫn\b|\bdẫn chiếu\b|\btại\b|\bđến\b|\bở\b|\bthì\b)*', re.I)
_CHAPTER_HEADING = re.compile(r'^Chương\s+(?P<number>[IVXLCDM]+|\d+)\b', re.I)
_SECTION_HEADING = re.compile(r'^Mục\s+(?P<number>\d+)\b', re.I)
_ARTICLE_HEADING = re.compile(rf'^Điều\s+(?P<label>{_LABEL})\b', re.I)
_ROMAN = dict(zip('IVXLCDM', (1, 5, 10, 50, 100, 500, 1000)))


def _ordinal(text):
    """Read a chapter number written in Arabic digits or Roman numerals."""
    text = text.strip().upper()
    if text.isdigit():
        return int(text)
    if not text or any(char not in _ROMAN for char in text):
        return None
    total, previous = 0, 0
    for value in (_ROMAN[char] for char in reversed(text)):
        total += value if value >= previous else -value
        previous = max(previous, value)
    return total


SectionIndex = namedtuple('SectionIndex', ('articles', 'ambiguous'))


def _section_index(tree):
    """Group a document's articles under the Chương and Mục headings of its own structure.

    The headings come from the parser's own SECTION_HEADING regions, so a heading line
    quoted inside a provision stays part of that provision and cannot move an article into
    another chapter. A chapter number that appears twice is kept but marked ambiguous, and
    nothing is resolved under it.
    """
    def position(row):
        return int(row['source_ref'].split(':')[1]), row['start']

    events = []
    for row in tree['outside']:
        if row['region'] != 'SECTION_HEADING':
            continue
        text = row['text'].strip()
        if match := _CHAPTER_HEADING.match(text):
            events.append((position(row), 'chapter', _ordinal(match['number'])))
        elif match := _SECTION_HEADING.match(text):
            events.append((position(row), 'section', _ordinal(match['number'])))
    for article in tree['articles']:
        if article['segments']:
            events.append((min(position(span) for span in article['segments']), 'article', article['label']))

    index, chapter, section, seen, ambiguous = defaultdict(list), None, None, set(), set()
    for _, kind, value in sorted(events, key=lambda event: event[0]):
        if kind == 'chapter':
            if value in seen:
                ambiguous.add(value)
            seen.add(value)
            chapter, section = value, None
        elif kind == 'section':
            section = value
        elif chapter is not None:
            index[(chapter, section)].append(value)
    return SectionIndex(dict(index), frozenset(ambiguous) - {None})


def _section_articles(index, key):
    """Resolve one cited Chương/Mục to the articles it holds, or nothing when ambiguous."""
    chapter, section = key
    if chapter in index.ambiguous:
        return None
    if chapter is not None and section is not None:
        return index.articles.get((chapter, section))
    if chapter is not None:
        return [label for (held, _), labels in index.articles.items()
                if held == chapter for label in labels] or None
    chapters = {held for held, inner in index.articles if inner == section}
    if len(chapters) != 1:
        return None
    only = chapters.pop()
    if only in index.ambiguous:
        return None
    return index.articles.get((only, section))


def _section_label(key):
    chapter, section = key
    parts = [f'Mục {section}'] if section is not None else []
    if chapter is not None:
        parts.append(f'Chương {chapter}')
    return ' '.join(parts)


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


def _negation_scope(head):
    """Say how a negation before a citation cue bears on it: certain, unclear, or absent."""
    if _UNCERTAIN_CLAUSE.search(head):
        return 'CERTAIN'
    before, _, between = head.rpartition(',')
    if before and _CUE_FILLER.fullmatch(between) and _UNCERTAIN_CLAUSE.search(before):
        return 'UNCLEAR'
    return None


def _citation_keys(parts):
    """Pair each cited Mục with the Chương stated after it, keeping the order written."""
    keys, pending = [], None
    for part in parts:
        value = _ordinal(part['number'])
        if value is None:
            return None
        if part['kind'].casefold() == 'mục':
            if pending is not None:
                keys.append((None, pending))
            pending = value
        else:
            keys.append((value, pending))
            pending = None
    if pending is not None:
        keys.append((None, pending))
    return list(dict.fromkeys(keys))


def _citation_section(text, number):
    """Read one affirmative citation that names Chương or Mục instead of a provision.

    Returns the sections it names and a note saying why nothing could be resolved. Every
    chương/mục written in the citation is resolved, so a citation naming several of them is
    never narrowed to one; a shape this reader cannot take apart is reported, not accepted.
    """
    mentions = list(_CITATION.finditer(text))
    if len(mentions) != 1 or _number(mentions[0]['number']) != number:
        return None, None
    mention = mentions[0]
    cues = list(_CITES.finditer(text, 0, mention.start()))
    if not cues:
        return None, None
    cue = cues[-1]
    tail = text[cue.end():mention.start()]
    parts = list(_SECTION_PART.finditer(tail))
    if not parts:
        return None, None
    lead = tail[:parts[0].start()]
    if not _SECTION_LEAD.fullmatch(lead) or _OTHER_UNIT.search(lead):
        return None, None
    if re.search(r'\b(?:Phụ lục|Tiểu mục|Mục|Mẫu số|Điều)\b', text[mention.end():], re.I):
        return None, None
    start, end = cue.start(), mention.end()
    for quote in re.finditer(r'“[^”]*(?:”|$)|"[^"]*(?:"|$)', text):
        if quote.start() < end and start < quote.end():
            return None, None
    negation = _negation_scope(text[:cue.start()])
    if negation == 'CERTAIN':
        return None, None
    if negation == 'UNCLEAR':
        return None, ('Câu dẫn chiếu chương hoặc mục có từ phủ định ngay trước dấu phẩy nên '
                      'chưa xác định được phủ định thuộc mệnh đề nào; giữ là chưa chắc chắn.')
    gaps = [tail[left.end():right.start()] for left, right in zip(parts, parts[1:])]
    gaps.append(tail[parts[-1].end():])
    if any(not _SECTION_FILLER.fullmatch(gap) for gap in gaps):
        return None, ('Câu dẫn chiếu nêu chương hoặc mục nhưng chưa phân giải được đầy đủ '
                      'danh sách chương/mục trong câu.')
    keys = _citation_keys(parts)
    if keys is None:
        return None, 'Không đọc được số chương hoặc mục trong câu dẫn chiếu.'
    if len(keys) > 1 and any(chapter is None for chapter, _ in keys):
        return None, ('Câu dẫn chiếu nêu nhiều mục nhưng không nêu rõ chương của từng mục '
                      'nên chưa phân giải được.')
    return (tuple(keys), start, end), None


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


def meaning_change(result):
    """Return direct semantic findings grounded in the V1 and S of this operation."""
    amendment = result['amendment']
    semantic = result.get('semantic_diff') or {}
    if (amendment.get('after_basis') != 'QUOTED'
            or (semantic.get('coverage') or {}).get('unexplained_indices')):
        return None
    before, after = amendment.get('before_text'), amendment.get('after_text')
    if not before or not after:
        return None
    original = amendment.get('evidence', [])
    regions = (result.get('text_diff') or {}).get('changes', [])
    if not regions:
        return None
    changes = {}
    for change in (result.get('semantic_diff') or {}).get('changes', []):
        if change['is_meaningful_change'] is not True or not change['aspects']:
            continue
        if all(_grounded_aspect(aspect, before, after, original, regions) for aspect in change['aspects']):
            changes[change['change_id']] = [aspect['field_group'] for aspect in change['aspects']]
    if not changes:
        return None
    return dict(change_ids=list(changes),
                field_groups=list(dict.fromkeys(group for groups in changes.values() for group in groups if group)))


def _grounded_aspect(aspect, before, after, original, regions):
    touched = False
    for document_id, side, unit in (('v1', 'old', before), ('s', 'new', after)):
        spans = []
        for evidence in aspect['evidence']:
            quote = evidence['quote']
            start = unit.find(quote)
            if (evidence['document_id'] != document_id or not quote.strip()
                    or start < 0 or unit.find(quote, start + 1) >= 0):
                continue
            if any(source['document_id'] == document_id and quote in source['quote']
                   and set(evidence['source_refs']) <= set(source['source_refs']) for source in original):
                spans.append((start, start + len(quote)))
        if not spans:
            return False
        touched |= any(max(start, change[side + '_start']) < min(end, change[side + '_end'])
                       for start, end in spans for change in regions)
    return touched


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
        return node, blocks, units, _structured_segments(tree), _section_index(tree)

    def verified_evidence(evidence):
        node_id = evidence['document_id']
        node, blocks, units, *_ = read_source(node_id)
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
        node, blocks, units, segments, _ = read_source(node_id)
        for evidence in edge['evidence']:
            ref, = evidence['source_refs']
            text = blocks[ref]
            if evidence['document_id'] != node_id or evidence['quote'] != text:
                raise ValueError('CITATION_EVIDENCE_MISMATCH')
            parsed = _citation_span(text, number)
            if parsed:
                target_key, start, end = parsed
                sections = (None,)
            else:
                found, note = _citation_section(text, number)
                if note:
                    issues.append(note)
                if not found:
                    continue
                sections, start, end = found
                target_key = None
            owners = [(key, lower, upper) for key, lower, upper in segments.get(ref, [])
                      if lower <= start < end <= upper]
            if len(owners) != 1:
                continue
            key, _, _ = owners[0]
            if len(units.get(key, [])) != 1:
                continue
            for section in sections:
                yield (None if section else target_key), section, dict(
                    document_id=node_id, document_number=node['number'], number=node['number'], source_ref=ref,
                    version_sha256=node['version']['snapshot_sha256'], **_location(key),
                    source_refs=[ref], quote=text[start:end], source_text=text, start=start, end=end,
                )

    source_errors = (OSError, KeyError, TypeError, ValueError, ParseError, BadZipFile)
    try:
        _, _, base_units, _, base_sections = read_source(base_id)
    except source_errors:
        return dict(state='PARTIAL', items=[], snapshot_id=snapshot,
                    issues=[*issues, 'Không đọc hoặc xác minh lại được nguồn V1 trong đồ thị.'])

    candidates = []
    for edge in graph.incident.get(base_id, ()):
        try:
            if edge['relation'] == 'CITES' and edge['target_id'] == base_id:
                candidates.extend((edge, key, None, evidence, [], section)
                                  for key, section, evidence in direct_citations(edge))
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
                    candidates.append((edge, _key(amended), amended, related, conditions, None))
        except source_errors:
            issues.append(f'Không đối chiếu được vị trí hoặc đoạn nguồn của cạnh {edge["id"]}.')

    rules = {edge['id']: edge for edge in graph.rule_edges
             if base_id in (edge['source_id'], edge['target_id'])}
    seen = set()
    for result in report['results']:
        item = result['amendment']
        instruction = instructions.get(instruction_id(item['instruction']))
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
        for edge, dependent_key, dependency, related, conditions, section in candidates:
            section_articles = _section_articles(base_sections, section) if section else None
            if section:
                if section_articles is None:
                    issues.append(
                        f'Chưa xác định được phạm vi {_section_label(section)} trong bản chụp V1 {number} '
                        f'cho dẫn chiếu của {related["document_number"]} tại {related["source_ref"]}.')
                    continue
                if changed_key[0] not in section_articles:
                    continue
                unit = changed_unit
            else:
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
                held_key = changed_key if section else dependent_key
                unit_quote = before if held_key == changed_key else unit['content']
                if not _touched(before, changes, unit_quote):
                    continue
                dependency = dict(document_id=base_id, document_number=number, number=number, version_sha256=digest,
                                  **_location(held_key), source_refs=unit['source_refs'], quote=unit['content'])
                reason = ('Quy định liên quan dẫn chiếu trực tiếp đến đơn vị có nội dung vừa thay đổi. '
                          'Loại quan hệ này chưa có quy tắc đánh giá tác động nên chưa kết luận được, '
                          'cần người rà soát mở quy định liên quan.')
                if section:
                    reason = (f'Quy định liên quan dẫn chiếu {_section_label(section)} của văn bản đích, '
                              f'phần này gồm Điều {", ".join(section_articles)}, trong đó có đơn vị vừa thay đổi. '
                              'Dẫn chiếu dừng ở mức chương hoặc mục, chưa chỉ tới điều khoản, nên chưa kết '
                              'luận được tác động; cần người rà soát mở quy định liên quan.')
                    if meaning := meaning_change(result):
                        impact_status = 'POTENTIALLY_AFFECTED'
                        impact_basis = 'CITATION_SECTION_MEANING_CHANGED'
                        assessment_fields = {'limits': ['CITATION_SECTION_SCOPE'], 'meaning_change': meaning}
                        reason += (' Báo cáo trực tiếp ghi nhận thay đổi ý nghĩa có nguồn ở cả V1 và S. '
                                   'Đây là tín hiệu để ưu tiên rà quy định dẫn chiếu ở B.')
            identity = (item['amendment_id'], edge['id'], tuple(related['source_refs']),
                        related['start'], section)
            if identity in seen:
                continue
            seen.add(identity)
            impact_basis = ('REFERENCE_ONLY' if reference_only else
                            impact_basis if impact_basis == 'CITATION_SECTION_MEANING_CHANGED' else
                            'RULE_VERIFIED' if impact_status != 'NOT_ASSESSED' else impact_basis)
            impact_id = f'{number}:{item["amendment_id"]}:{edge["id"]}:{related["start"]}'
            if section:
                chapter, subsection = section
                impact_id += f':{related["source_ref"]}:section:{chapter}:{subsection}'
            destination = references if reference_only else items
            destination.append(dict(
                id=impact_id,
                target_id=number, amendment_id=item['amendment_id'], edge_id=edge['id'],
                target_locator=item['target_locator'], relation_type=edge['relation'],
                relation_status='SUPPORTED', status='NEEDS_REVIEW', review_status='NEEDS_REVIEW',
                impact_status=impact_status, impact_basis=impact_basis,
                rule_id=edge.get('rule_id'), reference_only=reference_only,
                citation_scope=('SECTION' if section else 'PROVISION') if edge['relation'] == 'CITES' else None,
                cited_section=_section_label(section) if section else None,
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


def dependent_articles(graph, root, number, digest):
    """Articles of V1 that some corpus document is known to lean on.

    A scheduling hint only: the model budget for one target is small, so the
    operations that already have a candidate related provision are analysed
    first. Nothing here decides an impact, so the citing documents are read
    from the edge evidence rather than re-verified against their snapshot.
    """
    matches = [node for node in graph.nodes.values()
               if node.get('number') == number and (node.get('version') or {}).get('snapshot_sha256') == digest]
    if len(matches) != 1:
        return set()
    base_id = matches[0]['id']
    articles = set()
    sections = []
    for edge in graph.incident.get(base_id, ()):
        if edge['relation'] == 'CITES' and edge['target_id'] == base_id:
            for evidence in edge['evidence']:
                parsed = _citation_span(evidence['quote'], number)
                if parsed:
                    articles.add(parsed[0][0])
                    continue
                found, _ = _citation_section(evidence['quote'], number)
                if found:
                    sections.extend(found[0])
        elif edge['relation'] == 'SEMANTIC' and edge.get('status') == 'SUPPORTED':
            for evidence in edge['evidence']:
                if evidence.get('document_id') == base_id and evidence.get('article'):
                    articles.add(str(evidence['article']).casefold())
    if sections:
        try:
            node = graph.nodes[base_id]
            path = (root / node['source']['path']).resolve()
            if (path.is_relative_to((root / CORPUS_DIR).resolve())
                    and sha256(path.read_bytes()).hexdigest() == digest):
                index = _section_index(parse_docx(path, document_id=base_id))
                for section in sections:
                    articles.update(label.casefold() for label in (_section_articles(index, section) or ()))
        except (OSError, KeyError, TypeError, ValueError, ParseError, BadZipFile):
            return articles
    return articles
