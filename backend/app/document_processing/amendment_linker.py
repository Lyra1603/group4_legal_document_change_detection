"""Narrow, source-bound demo Linker. Unsupported instructions remain visible.

Supports one literal phrase replacement at one explicit locator, or a quoted
whole point/clause/article replacement. Does not infer legal effect or identity
from a matching article number alone when S names another document.
"""
import re
import unicodedata

from ..schemas.report_validation import validate_amendment
from .document_number import normalize_document_number

NUMBER = re.compile(r'(?:^|[\n\t])\s*Số\s*:?\s*(\d+/\d{4}/[^\s;,]+)', re.I)
DOC_CODE = re.compile(r'\b\d{1,6}\s*/\s*\d{4}\s*/\s*[A-ZĐ][A-ZĐ0-9]*(?:\s*[-–—‑−]\s*[A-ZĐ0-9]+)*', re.I)
LOCATOR = re.compile(r'\bĐiều\s+(\d+[a-zđ]?)\b', re.I)
CLAUSE = re.compile(r'\bkhoản\s+(\d+[a-zđ]?)\b', re.I)
POINT = re.compile(r'\bđiểm\s+([a-zđ])\b', re.I)
ACTION = re.compile(r'^(?:Sửa đổi|Bổ sung|Bãi bỏ|Thay thế|Đánh lại số|Chuyển|Tách|Hợp nhất|Thay\s+(?:cụm\s+)?từ)\b|^(?:Điểm|Khoản|Điều)\s+.+?\bđược\s+(?:sửa đổi|thay thế|bãi bỏ|bổ sung|chuyển|tách|hợp nhất|đánh lại số)', re.I)
PHRASE = re.compile(r'Thay\s+(?:cụm\s+)?từ\s+[“"](?P<old>[^”"]+)[”"]\s+bằng\s+(?:cụm\s+từ\s+|từ\s+)?[“"](?P<new>[^”"]+)[”"]\s+tại\s+(?P<locator>.+?)\.?$', re.I)
DOCUMENT_NAME = re.compile(
    r'\bvăn bản\s+.+?(?=\s+(?:bằng\s+nội dung|như sau|được\s|tại\s)|[,.;:\n]|$)', re.I)
DOCUMENT_REFERENCE = re.compile(r'\b(?:văn bản|thông tư|nghị định|quyết định|pháp lệnh|luật)\b', re.I)


def issue(code, message, aid=None):
    return {'stage': 'linker', 'code': code, 'message': message, 'amendment_id': aid}


def _body(text):
    text = re.sub(r'^\s*Điều\s+\d+[a-zđ]?\s*[.:]\s*', '', text, flags=re.I)
    return re.sub(r'^\s*\d+\s*\.\s*', '', text).strip()


def _normalize_identity(text):
    return ' '.join(unicodedata.normalize('NFC', text).casefold().split()).strip(' .;:')


PRIOR_AMENDMENT_CLAUSE = re.compile(
    r'\b(?:\u0111\u00e3\s+)?\u0111\u01b0\u1ee3c\s+s\u1eeda\s+\u0111\u1ed5i,\s*b\u1ed5\s+sung\b(?P<tail>.*)$', re.I | re.S)
PRIOR_AMENDMENT_AGENT = re.compile(r'\b(?:theo|b\u1edfi|t\u1ea1i|c\u1ee7a)\b', re.I)


def _split_target_and_prior(target):
    """Separate target document from intermediate amending documents in a lead-in clause."""
    match = PRIOR_AMENDMENT_CLAUSE.search(target)
    if not match:
        return target, []
    head = target[:match.start()]
    tail = match.group('tail')
    head_codes = DOC_CODE.findall(head)
    head_names = DOCUMENT_NAME.findall(head)
    tail_codes = list(dict.fromkeys(normalize_document_number(c) for c in DOC_CODE.findall(tail)))
    if (head_codes or head_names) and tail_codes and PRIOR_AMENDMENT_AGENT.search(tail):
        return head, tail_codes
    return target, []


def _document_hint(text):
    """Read only the target part of a phrase command, not its quoted payload."""
    phrase = PHRASE.search(text)
    raw_target = phrase['locator'] if phrase else text
    target, prior_codes = _split_target_and_prior(raw_target)
    codes = list(dict.fromkeys(normalize_document_number(code) for code in DOC_CODE.findall(target)))
    prior_codes = [code for code in prior_codes if code not in codes]
    names = list(dict.fromkeys(_normalize_identity(m.group()) for m in DOCUMENT_NAME.finditer(target)))
    return codes, names, bool(DOCUMENT_REFERENCE.search(target)), prior_codes


def analyze_target_hint(text, scope):
    codes, names, explicit, prior_codes = _document_hint(text)
    used_scope = False
    if not (codes or names or explicit):
        codes, names, _, scope_prior = _document_hint(scope)
        prior_codes = list(dict.fromkeys(prior_codes + scope_prior))
        used_scope = True
    return codes, names, prior_codes, used_scope


def target_hint(text, scope):
    codes, names, _, _ = analyze_target_hint(text, scope)
    return codes, names


def base_document_numbers(blocks):
    header_blocks = []
    for block in blocks:
        if re.match(r'^\s*Điều\s+\d+[a-zđ]?\s*[.:]', block['text'], re.I):
            break
        header_blocks.append(block['text'])
    header = '\n'.join(header_blocks)
    numbers = []
    for match in NUMBER.finditer(header):
        try:
            numbers.append(normalize_document_number(match.group(1)))
        except ValueError:
            continue
    return header, list(dict.fromkeys(numbers))


def _target_document(text, scope, base_header, base_numbers):
    """Require positive identity evidence before touching V1."""
    codes, names = target_hint(text, scope)
    hint = ', '.join(code.casefold() for code in codes) if codes else ', '.join(names)
    reason = ('TARGET_DOCUMENT_UNRESOLVED',
              'Chưa đủ căn cứ xác minh văn bản đích là V1; giữ chỉ dẫn, không áp dụng theo số Điều trùng nhau.')
    if len(codes) == 1:
        if len(base_numbers) == 1:
            if codes[0] == base_numbers[0]:
                return 'APPLIES', 'v1', None
            return 'OTHER_DOCUMENT', hint, ('TARGET_OTHER_DOCUMENT', 'Số hiệu văn bản đích đã xác định khác V1 đã chọn.')
    elif not codes and len(names) == 1:
        # Exact whole header-line match, never a substring or fuzzy-name match.
        header_names = {_normalize_identity(line) for line in base_header.splitlines()
                        if re.fullmatch(r'\s*văn bản\s+[^\n]+', line, re.I)}
        if len(header_names) == 1 and names[0] in header_names:
            return 'APPLIES', 'v1', None
    return 'UNRESOLVED', hint, reason


def _operation(text):
    if re.search(r'^(?:Bãi bỏ)\b|\bđược bãi bỏ\b', text, re.I):
        return 'REPEAL', False
    if re.search(r'^Bổ sung\b|\bđược bổ sung\b', text, re.I):
        return 'ADD', False
    if re.search(r'^(?:Sửa đổi|Thay thế|Thay\s+(?:cụm\s+)?từ)\b|\bđược\s+(?:sửa đổi|thay thế)\b', text, re.I):
        # Explicitly excluded actions cannot become AMEND via a quoted payload.
        if not re.match(r'^(?:Chuyển|Tách|Hợp nhất|Đánh lại số)\b', text, re.I):
            return 'AMEND', True
    return 'UNRESOLVED', False


def _quoted(blocks, index):
    selected = []
    for position in range(index + 1, min(index + 81, len(blocks))):
        text = blocks[position]['text']
        if not text.strip():
            if selected:
                selected.append(blocks[position])
            continue
        if not selected and not text.lstrip().startswith(('“', '"')):
            return None
        selected.append(blocks[position])
        joined = '\n'.join(b['text'] for b in selected)
        if len(joined) > 30000:
            return None
        opening = joined.lstrip()[0]
        balanced = joined.count('“') == joined.count('”') if opening == '“' else joined.count('"') % 2 == 0
        closing = re.search(r'[”"]\s*[.;]?\s*$', joined)
        if balanced and closing:
            start = joined.index(opening) + 1
            return joined[start:closing.start()], [b['source_ref'] for b in selected], position
    return None


def iter_directives(blocks):
    """Yield the same source-bound directives for lookup and pairwise linking."""
    scope = ''
    consumed = -1
    for index, block in enumerate(blocks):
        raw, text = block['text'], _body(block['text'])
        if index <= consumed:
            continue
        if re.match(r'^\s*Điều\s+\d+[a-zđ]?\s*[.:]', raw, re.I):
            scope = text
        if not ACTION.search(text):
            continue
        # A generic amendment article heading scopes concrete child directives.
        if text.casefold() in {'sửa đổi', 'sửa đổi, bổ sung'}:
            continue
        if re.search(r'một số điều', text, re.I) and not LOCATOR.search(text):
            continue
        quote = None if PHRASE.search(text) else _quoted(blocks, index)
        if quote:
            consumed = quote[2]
        yield block, text, scope, quote


def link_amendments(boundary, *, verified_base_number=None):
    documents, units = boundary.documents, boundary.units
    base_header, base_numbers = base_document_numbers(documents['v1']['blocks'])
    if not base_numbers and verified_base_number:
        base_numbers = [verified_base_number]
    items, warnings = [], []
    for block, text, scope, quote in iter_directives(documents['s']['blocks']):
        raw = block['text']
        aid = f"s:amendment_{len(items)+1}"
        instruction = {'document_id': 's', 'source_refs': [block['source_ref']], 'quote': raw}
        item = {'amendment_id': aid, 'operation': 'UNRESOLVED', 'instruction': instruction,
                'target_document': '', 'target_locator': text, 'target_unit_ids': [],
                'applicability': 'UNRESOLVED', 'before_text': None, 'after_text': None,
                'after_basis': 'UNRESOLVED', 'evidence': [instruction], 'effect_info': [],
                'context': {'general_context': '', 'evidence': [], 'references': []},
                'needs_review': True, 'review_reason': 'Chưa xác minh đầy đủ ngữ cảnh và hiệu lực pháp lý.'}
        locators = LOCATOR.findall(text)
        clauses, points = CLAUSE.findall(text), POINT.findall(text)
        applicability, document, reason = _target_document(text, scope, base_header, base_numbers)
        item['target_document'] = document
        item['operation'], supported_operation = _operation(text)
        if applicability != 'APPLIES':
            item['applicability'] = applicability
        elif len(locators) != 1 or len(clauses) > 1 or len(points) > 1 or (points and not clauses):
            reason = ('UNSUPPORTED_LOCATOR', 'Demo cần đúng một Điều, tùy chọn một khoản và một điểm; chưa hỗ trợ nhiều đích.')
        else:
            key = (locators[0].casefold(), clauses[0].casefold() if clauses else None, points[0].casefold() if points else None)
            targets = units['v1'].get(key, [])
            if len(targets) != 1:
                reason = ('TARGET_NOT_UNIQUE', 'Không tìm thấy duy nhất vị trí đích trong V1; không tự đoán theo tên gần giống.')
            else:
                target = targets[0]
                item.update(applicability='APPLIES', target_locator=target['id'], target_unit_ids=[target['unit_id']])
                if not supported_operation:
                    reason = ('UNSUPPORTED_OPERATION', 'Demo chưa hỗ trợ thao tác này; giữ chỉ dẫn và đích, không tự chuyển thành AMEND.')
                else:
                    phrase = PHRASE.search(text)
                    if phrase and target['content'].count(phrase['old']) == 1:
                        item.update(before_text=target['content'], after_text=target['content'].replace(phrase['old'], phrase['new'], 1), after_basis='DERIVED')
                    elif phrase:
                        reason = ('PHRASE_NOT_UNIQUE', 'Cụm từ cũ không xuất hiện đúng một lần ở đích; chưa áp dụng sửa đổi.')
                    elif quote:
                        value, refs, _ = quote
                        prefix = rf'^{re.escape(points[0])}\)' if points else rf'^{re.escape(clauses[0])}\.' if clauses else rf'^Điều\s+{re.escape(locators[0])}\s*[.:]'
                        if not re.search(prefix, value.strip(), re.I):
                            reason = ('QUOTED_TARGET_MISMATCH', 'Nhãn của nội dung trích dẫn không khớp đơn vị đích; chưa hỗ trợ đánh lại số.')
                        else:
                            item.update(before_text=target['content'], after_text=value, after_basis='QUOTED')
                            item['evidence'].append({'document_id': 's', 'source_refs': refs, 'quote': value})
                    else:
                        reason = ('UNSUPPORTED_INSTRUCTION', 'Chưa nhận được một lệnh thay cụm từ hoặc đoạn thay thế trích nguyên văn đóng/mở đầy đủ.')
                    if item['before_text'] is not None:
                        item['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'], 'quote': target['content']})
        if reason:
            item['review_reason'] = reason[1]
            warnings.append(issue(*reason, aid))
        else:
            warnings.append(issue('CONTEXT_NOT_CONFIRMED', item['review_reason'], aid))
        validate_amendment(item, documents, boundary.clauses)
        items.append(item)
    if not items:
        warnings.append(issue('INSTRUCTIONS_NOT_RECOGNIZED', 'Chưa nhận diện được chỉ dẫn thuộc mẫu hỗ trợ; không được kết luận văn bản không có thay đổi.'))
    return items, warnings
