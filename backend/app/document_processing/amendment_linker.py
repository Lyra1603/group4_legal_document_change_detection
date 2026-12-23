"""Narrow, source-bound demo Linker. Unsupported instructions remain visible.

Supports explicit literal replacements, quoted unit replacements, and bounded
atomic clause/add-article plans. Unsupported grammar stays visible for review.
Does not infer legal effect or identity from a matching article number alone.
"""
import re
import unicodedata

from ..schemas.report_validation import validate_amendment
from .document_number import normalize_document_number
from .atomic_amendments import ARTICLE_HEADING as QUOTED_ARTICLE_HEADING, article_heading_label, plan, link_plans, plan_article_addition

NUMBER = re.compile(r'(?:^|[\n\t])\s*Số\s*:?\s*(\d+/\d{4}/[^\s;,]+)', re.I)
DOC_CODE = re.compile(r'\b\d{1,6}\s*/\s*\d{4}\s*/\s*[A-ZĐ][A-ZĐ0-9]*(?:\s*[-–—‑−]\s*[A-ZĐ0-9]+)*', re.I)
LOCATOR = re.compile(r'\bĐiều\s+(\d+[a-zđ]?)\b', re.I)
CLAUSE = re.compile(r'\bkhoản\s+(\d+[a-zđ]?)\b', re.I)
POINT = re.compile(r'\bđiểm\s+(\d+\.\d+|[a-zđ]\d*)\b', re.I)
ACTION = re.compile(r'^(?:Sửa đổi|Bổ sung|Bãi bỏ|(?:Lược\s+)?Bỏ\s+(?:cụm\s+)?từ|Thay thế|Đánh lại số|Chuyển|Tách|Hợp nhất|Thay\s+(?:cụm\s+)?từ)\b|^(?:Điểm|Khoản|Điều)\s+.+?\bđược\s+(?:sửa đổi|thay thế|bãi bỏ|bổ sung|chuyển|tách|hợp nhất|đánh lại số)'
                    r'|^(?:Trong\s[^“”"\n]*?,\s*)?Cụm\s+từ\s+[“"].*?[”"].*?\bđược\s+(?:thay|sửa đổi)\b', re.I)
PHRASE = re.compile(r'^(?:(?:Thay(?:\s+thế)?|Sửa đổi)\s+)?(?:cụm\s+)?từ\s+[“"](?P<old>[^”"]+)[”"]\s+(?:bằng|thành)\s+(?:cụm\s+từ\s+|từ\s+)?[“"](?P<new>[^”"]+)[”"]\s+tại\s+(?P<locator>.+?)\.?$', re.I)
WHOLE_PHRASE = re.compile(r'Thay\s+(?:cụm\s+)?từ\s+[“"](?P<old>[^”"]+)[”"]\s+bằng\s+(?:cụm\s+từ\s+|từ\s+)?[“"](?P<new>[^”"]+)[”"]\s*[.;]?$', re.I)
ARTICLE_HEADING = re.compile(r'^\s*Điều\s+\d+[a-zđ]?\s*[.:]', re.I)
CLAUSE_HEADING = re.compile(r'^\s*\d+[a-zđ]?\s*[.)]\s+', re.I)
POINT_HEADING = re.compile(r'^\s*[a-zđ]\)\s+', re.I)
PHRASE_GROUP_HEADING = re.compile(r'^thay thế\s+(?:một số\s+)?(?:cụm\s+)?từ\b.*:\s*$', re.I)
PHRASE_LOCATION = re.compile(
    r'(?:(?:điểm\s+(?P<point>[a-zđ])\s+)?(?P<clauses>khoản\s+\d+[a-zđ]?'
    r'(?:\s+và\s+khoản\s+\d+[a-zđ]?)*)\s+)?Điều\s+(?P<article>\d+[a-zđ]?)\b', re.I)
LOCATION_SEPARATOR = re.compile(r'\s*(?:,|và)\s+', re.I)
NON_BODY_LOCATION = re.compile(r'^(?:tại\s+)?(?:Mẫu|Phụ lục)\s+(?:số\s+)?\d', re.I)
LOCATOR_LIST = re.compile(
    r'\b(?:Điều|khoản|điểm)\s+(?:\d+[a-zđ]?|[a-zđ])\s*'
    r'(?:,|\bvà\b|\bđến\b)\s*(?:\d+[a-zđ]?|[a-zđ])\b', re.I)
DOCUMENT_NAME = re.compile(
    r'\bvăn bản\s+.+?(?=\s+(?:bằng\s+nội dung|như sau|được\s|tại\s)|[,.;:\n]|$)', re.I)
DOCUMENT_REFERENCE = re.compile(r'\b(?:văn bản|thông tư|nghị định|quyết định|pháp lệnh|luật)\b', re.I)
REFERENCE_CLAUSE = re.compile(
    r'\b(?:theo\s+quy\s+định\s+tại|dẫn\s+chiếu\s+(?:đến|tới)|căn\s+cứ\s+vào)\b', re.I)
QUOTED_TEXT = re.compile(r'“[^”]*”|"[^"]*"|‘[^’]*’|«[^»]*»')
# What a repeal removes: a structural unit, or only part of a unit's wording
# (a phrase, a sentence, quoted content). Only the first can make a unit ABSENT.
PARTIAL_REPEAL = re.compile(
    r'^(?:Bãi bỏ|(?:Lược\s+)?Bỏ)\s+(?:các\s+|một số\s+|toàn bộ\s+)?(?:cụm\s+từ|từ\s+ngữ|từ|chữ|nội\s+dung|đoạn|câu|phần|ý|dấu|cụm)\b'
    r'|^Bãi bỏ\b[^\n]*?[“"‘«\']', re.I)


_QUOTED = r'[“"‘](?P<{}>[^“”"‘’]+)[”"’]'
_PHRASE_WORD = r'(?:(?:các\s+)?cụm\s+từ|từ|nội\s+dung)'
PHRASE_AT = re.compile(
    rf'^(?:Thay(?:\s+thế)?|Sửa đổi)\s+{_PHRASE_WORD}\s+{_QUOTED.format("old")}\s+(?:quy\s+định\s+)?tại\s+(?P<locator>[^“”"]+?)'
    rf'\s+(?:bằng|thành)\s+(?:{_PHRASE_WORD}\s+)?{_QUOTED.format("new")}\s*[.;]?$', re.I)
PHRASE_INSERT = re.compile(
    rf'^Bổ sung\s+(?:thêm\s+)?{_PHRASE_WORD}\s+{_QUOTED.format("new")}\s+(?:vào\s+)?(?:phía\s+|ngay\s+)?(?P<side>trước|sau)\s+'
    rf'(?:{_PHRASE_WORD}\s+)?{_QUOTED.format("old")}\s+(?:quy\s+định\s+)?tại\s+(?P<locator>[^“”"]+?)\s*[.;]?$', re.I)


def _phrase_edit(text):
    """(old, new, side, locator) of a command editing words inside units it names.

    side is None for a replacement, "trước"/"sau" for words put next to others.
    """
    match = PHRASE_INSERT.match(text)
    if match:
        return match['old'], match['new'], match['side'].casefold(), match['locator']
    match = PHRASE_AT.match(text) or PHRASE.fullmatch(text)
    return (match['old'], match['new'], None, match['locator']) if match else None


PASSIVE_PHRASES = re.compile(
    rf'^(?P<parts>{_PHRASE_WORD}\s+[“"].+?)\s+được\s+(?:thay(?:\s+thế)?|sửa\s+đổi)\s+(?:bằng|thành)\s+'
    rf'(?:{_PHRASE_WORD}\s+)?{_QUOTED.format("new")}\s*[.;]?$', re.I)
PHRASE_PART = re.compile(
    rf'(?:^|,\s*|;\s*|\s+và\s+){_PHRASE_WORD}\s+{_QUOTED.format("old")}\s+(?:quy\s+định\s+)?tại\s+(?P<locator>[^“”"]+?)'
    rf'(?=(?:,|;|\s+và)\s+{_PHRASE_WORD}\s+[“"]|$)', re.I)


def _passive_phrases(text):
    """Edits of 'Cụm từ "A" tại Điều 3, cụm từ "B" tại Điều 19 được thay bằng cụm từ "C"', or None."""
    match = PASSIVE_PHRASES.match(text)
    if not match:
        return None
    parts = list(PHRASE_PART.finditer(match['parts']))
    # Every character belongs to one part; a phrase without its place is not guessed.
    if not parts or ''.join(part.group() for part in parts) != match['parts']:
        return None
    return [(part['old'], match['new'], None, part['locator']) for part in parts]


_SLOT = r'«\d+»'
_PHRASE_SLOT = rf'(?:{_PHRASE_WORD}\s+)?{_SLOT}'
SERIES_REPEAL = re.compile(
    rf'(?:Bãi bỏ|(?:Lược\s+)?Bỏ)\s+(?:các\s+)?(?P<old>{_PHRASE_WORD}\s+{_SLOT}(?:\s*(?:,|và)\s*{_PHRASE_SLOT})*)\s+tại\s+(?P<place>[^«]+)', re.I)
SERIES_REPLACE = re.compile(
    rf'(?:Thay(?:\s+thế)?|Sửa đổi)\s+{_PHRASE_WORD}\s+(?P<old>{_SLOT})\s+(?:bằng|thành)\s+(?P<new>{_PHRASE_SLOT})\s+tại\s+(?P<place>[^«]+)', re.I)
_BESIDE = rf'(?:vào\s+)?(?:phía\s+|ngay\s+)?(?P<side>trước|sau)\s+(?P<old>{_PHRASE_SLOT})\s+tại\s+(?P<place>[^«]+?)'
SERIES_BESIDE = re.compile(rf'{_BESIDE}(?=(?:\s*,|\s+và)\s+(?:vào\s+)?(?:phía\s+|ngay\s+)?(?:trước|sau)\s+|$)', re.I)
SERIES_INSERT = re.compile(rf'Bổ sung\s+(?:thêm\s+)?{_PHRASE_WORD}\s+(?P<new>{_SLOT})\s+(?P<rest>.+)', re.I)
# Places smaller than a unit: its title, or its text before the first khoản or điểm.
SPECIAL_PLACE = re.compile(
    r'(?P<title>(?:tên(?:\s+gọi)?|tiêu đề)\s+(?:của\s+)?Điều\s+(?P<article>\d+[a-zđ]?)(?!\w))'
    r'|(?P<division>(?:tên(?:\s+gọi)?|tiêu đề)\s+(?:của\s+)?(?:Mục|Chương|Phần)\s+\w+(?:\s+Chương\s+\w+)?)'
    r'|đoạn\s+mở\s+đầu\s+(?:của\s+)?(?P<lead>(?:điểm\s+[a-zđ]\s+)?(?:khoản\s+\d+[a-zđ]?\s+)?Điều\s+\d+[a-zđ]?)(?!\w)', re.I)


def _phrase_places(locator):
    """[(key or None, "title"/"lead"/None, wording)] of the places a phrase command lists, or None."""
    places, position = [], 0
    for match in [*SPECIAL_PLACE.finditer(locator), None]:
        between = locator[position:match.start() if match else len(locator)]
        between = re.sub(r'^(?:[\s,;.]|và\b|tại\b)+|(?:[\s,;]|\bvà|\btại)+$', '', between, flags=re.I)
        if between and not (position and re.match(r'(?:của|tại)\s', between, re.I) and not LOCATOR.search(between)):
            keys = locator_list(between) if re.match(r'(?:các\s+)?(?:Điều|khoản|điểm)\s', between, re.I) else None
            if not keys:
                return None
            places += [(key, None, None) for key in keys]
        if match is None:
            break
        position = match.end()
        if match['title']:
            places.append(((match['article'].casefold(), None, None), 'title', None))
        elif match['division']:
            places.append((None, None, match['division']))
        else:
            places.append((locator_list(match['lead'])[0], 'lead', None))
    return places or None


def _phrase_series(text):
    """[(old phrases, new, side, places)] of a command with several phrase edits, or None.

    'Bãi bỏ cụm từ "A" tại khoản 1 Điều 3; bổ sung cụm từ "B" vào sau cụm từ "C"
    tại khoản 4 Điều 3 và vào sau cụm từ "D" tại khoản 5 Điều 3'. new is None for
    a removal. Every part must be readable, or the whole command stays held.
    """
    quotes = []

    def slot(match):
        quotes.append(match.group()[1:-1])
        return f'«{len(quotes) - 1}»'

    masked = QUOTED_TEXT.sub(slot, text)
    said = lambda part: [quotes[int(n)] for n in re.findall(r'«(\d+)»', part)]
    edits = []
    for command in filter(None, (part.strip(' .\t\n') for part in masked.split(';'))):
        if match := SERIES_REPEAL.fullmatch(command):
            edits.append((said(match['old']), None, None, _phrase_places(match['place'])))
        elif match := SERIES_REPLACE.fullmatch(command):
            edits.append((said(match['old']), said(match['new'])[0], None, _phrase_places(match['place'])))
        elif match := SERIES_INSERT.fullmatch(command):
            found = list(SERIES_BESIDE.finditer(match['rest']))
            if not found or re.sub(r'(?:[\s,]|\bvà\b)+', '', SERIES_BESIDE.sub('', match['rest'])):
                return None
            edits += [(said(one['old']), said(match['new'])[0], one['side'].casefold(), _phrase_places(one['place'])) for one in found]
        else:
            return None
    return edits if edits and all(edit[3] for edit in edits) else None


def _needs_series(series):
    """Whether a command says more than one phrase edit over whole units."""
    return bool(series) and (len(series) > 1 or len(series[0][0]) > 1
                             or any(kind or key is None for key, kind, _ in series[0][3]))


def issue(code, message, aid=None):
    return {'stage': 'linker', 'code': code, 'message': message, 'amendment_id': aid}


PASSIVE_WITHOUT_DUOC = re.compile(
    r'^((?:Điều|Khoản|Điểm)\s[^“”"\n:]{1,120}?)(?<!được)\s+(sửa đổi(?:,\s*bổ sung)?\s+như sau\s*:)', re.I)


# "Thay thế điều 17 bằng điều 17 mới như sau:" says no more than "Thay thế điều 17 như sau:".
REPLACED_BY_NEW = re.compile(
    r'^(Thay\s+thế\s+[^“”"\n]*?)\s+bằng\s+(?:Điều|khoản|điểm)\s+(?:[\w.]+\s+)?mới(?=\s+như\s+sau\s*:)', re.I)


def _body(text):
    """The wording of a command without its label, spelled for matching only.

    Non-breaking spaces become plain spaces, "Điều 44 sửa đổi như sau:" gets its
    usual "được" and "Sửa đổi lại" is "Sửa đổi". Evidence always quotes the
    block itself, never this text.
    """
    text = PASSIVE_WITHOUT_DUOC.sub(r'\1 được \2', _unlabelled(text.replace('\xa0', ' ')))
    text = re.sub(r'^(Sửa đổi)\s+lại\s', r'\1 ', text, flags=re.I)
    return REPLACED_BY_NEW.sub(r'\1', text)


def _unlabelled(text):
    for label in (ARTICLE_HEADING, CLAUSE_HEADING, POINT_HEADING):
        if match := label.match(text):
            return text[match.end():].strip()
    return text.strip()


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


# "Điều 3 của Thông tư số 10/2020/TT-BTP được sửa đổi, bổ sung năm 2023 như sau:": the
# history of the target document is not a second operation of the command.
DOCUMENT_HISTORY = re.compile(
    rf'(?P<document>{DOC_CODE.pattern}[^“”"]*?)\s+(?:đã\s+)?được\s+(?:sửa đổi|bổ sung|thay thế)(?:,\s*bổ sung)?\s+'
    r'(?=(?:năm|bởi|theo|tại|một số)\b)[^“”"]*?(?=\s+(?:như sau|bằng|thành)\b|\s*[.;:]?$)', re.I)


def _without_history(text):
    return DOCUMENT_HISTORY.sub(r'\g<document>', text) if re.match(r'^(?:Sửa đổi|Bổ sung|Bãi bỏ|Thay)\b', text, re.I) else text


# A target document is named by its number, then its date, issuer and title.
# A number that appears only after the title has started belongs to that title
# ("... quy định chi tiết ... thi hành Nghị quyết số 35/2000/QH10") and is not a
# second target. Coordinated targets ("Luật A số X, Luật B số Y") have no title
# words between them and stay separate, so they still block a single target.
TITLE_WORDS = re.compile(r'\b(?:quy\s+định|hướng\s+dẫn|về\s+việc|thi\s+hành|theo)\b', re.I)
COORDINATED_TARGET = re.compile(
    r'(?:,|\bvà\b)\s*(?:Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|Thông\s+tư(?:\s+liên\s+tịch)?|'
    r'Quyết\s+định)\b[^,;]{0,80}?\bsố\s*$', re.I)


def _named_codes(target):
    matches = list(DOC_CODE.finditer(target))
    if not matches:
        return []
    kept = [matches[0]]
    for match in matches[1:]:
        between = target[kept[-1].end():match.start()]
        if not TITLE_WORDS.search(between) or COORDINATED_TARGET.search(between):
            kept.append(match)
    return [match.group() for match in kept]


# "Phụ lục I ban hành kèm theo Thông tư này" is attached to S itself. It never
# names the document S amends, so the heading above still decides that.
ATTACHED_TO_S = re.compile(
    r'\b(?:ban\s+hành\s+)?kèm\s+theo\s+(?:Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|'
    r'Thông\s+tư(?:\s+liên\s+tịch)?|Quyết\s+định)\s+này\b', re.I)


def _document_hint(text):
    """Read only the target part of a phrase command, not its quoted payload."""
    phrase = PHRASE.search(text)
    raw_target = phrase['locator'] if phrase else ('' if WHOLE_PHRASE.fullmatch(text) else text)
    raw_target = ATTACHED_TO_S.sub(' ', QUOTED_TEXT.sub(' ', raw_target))
    raw_target = re.split(r'\bnhư sau\s*:', raw_target, maxsplit=1, flags=re.I)[0]
    target, prior_codes = _split_target_and_prior(raw_target)
    target = REFERENCE_CLAUSE.split(target, maxsplit=1)[0]
    codes = list(dict.fromkeys(normalize_document_number(code) for code in _named_codes(target)))
    prior_codes = [code for code in prior_codes if code not in codes]
    names = list(dict.fromkeys(_normalize_identity(m.group()) for m in DOCUMENT_NAME.finditer(target)))
    return codes, names, bool(DOCUMENT_REFERENCE.search(target)), prior_codes


TITLE_KIND = r'(?:Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|Thông\s+tư|Quyết\s+định)'
TITLE_END = re.compile(r'^(?:Căn\s+cứ|Theo\s+đề\s+nghị|Xét\s+đề\s+nghị|Điều\s+\d+)', re.I)


def title_target(blocks):
    """(text, block) of the one document the title of S says it amends, or None.

    "Thông tư sửa đổi, bổ sung một số điều của Thông tư số 32/2014/TT-BCT" names
    the target of commands that name none. A title naming two documents, or
    none by number, proves nothing.
    """
    found = []
    for block in blocks[:40]:
        text = ' '.join(unicodedata.normalize('NFC', block['text']).split())
        if TITLE_END.match(text):
            break
        match = re.search(rf'\b(?:sửa\s+đổi|bổ\s+sung|bãi\s+bỏ)\b.*?\b{TITLE_KIND}\b.*$', text, re.I)
        if match and DOC_CODE.search(match.group()):
            found.append((match.group(), block))
    codes = {normalize_document_number(code) for text, _ in found for code in DOC_CODE.findall(text)}
    return found[0] if len(codes) == 1 else None


def _misprints(scope, title):
    """Whether a heading spells the number in the title without its second slash ("156/1999 QĐ-UB")."""
    codes, names, _, _ = _document_hint(scope)
    serial, year, symbol = re.split(r'\s*/\s*', DOC_CODE.search(title).group(), maxsplit=2)
    return not codes and not names and bool(re.search(rf'(?<![\d/]){serial}\s*/\s*{year}\s+{re.escape(symbol)}(?!\w)', scope, re.I))


ENACTED_TARGET = re.compile(
    rf'\bban\s+hành\s+{TITLE_KIND}\s+(?:sửa\s+đổi|bổ\s+sung)[^.;]*?\bmột\s+số\s+điều\s+của\s+'
    rf'(?P<name>{TITLE_KIND}\s+[^.;,/\d]+?)\s+số\s+(?P<code>\d+/[^\s.,;]+)\s*(?:[.;,]|$)', re.I)


def enacted_target(blocks):
    """(name, text, block) of the document the enacting clause of S numbers, or None.

    "Quốc hội ban hành Luật sửa đổi, bổ sung một số điều của Luật Tổ chức Tòa án
    nhân dân số 34/2024/QH15." gives the number its own Điều 1 leaves out. The
    clause is often broken over several paragraphs; block is the one that prints
    the number.
    """
    text, starts = '', []
    for block in blocks[:60]:
        line = ' '.join(unicodedata.normalize('NFC', block['text']).split())
        if re.match(r'Điều\s+\d', line, re.I):
            break
        starts.append((len(text), block))
        text += line + ' '
    found = [m for m in ENACTED_TARGET.finditer(text) if DOC_CODE.fullmatch(m['code'])]
    if len(found) != 1:
        return None
    match = found[0]
    block = [b for start, b in starts if start <= match.start('code')][-1]
    return _normalize_identity(match['name']), match.group(), block


def _names_enacted(scope, enacted):
    """True when a heading ends with exactly the name the enacting clause numbers."""
    if not enacted or DOC_CODE.search(scope):
        return False
    head = _normalize_identity(re.sub(r'\s+như\s+sau\s*:?\s*$', '', scope, flags=re.I))
    return bool(re.search(rf'\bmột số điều của {re.escape(enacted[0])}$', head))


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
    if re.search(r'^(?:Bãi bỏ|(?:Lược\s+)?Bỏ\s+(?:cụm\s+)?từ)\b|\bđược bãi bỏ\b', text, re.I):
        return 'REPEAL', False
    if re.search(r'^Bổ sung\b|\bđược bổ sung\b', text, re.I):
        return 'ADD', False
    if re.search(r'^(?:Sửa đổi|Thay thế|Thay\s+(?:cụm\s+)?từ)\b|\bđược\s+(?:sửa đổi|thay thế)\b', text, re.I):
        # Explicitly excluded actions cannot become AMEND via a quoted payload.
        if not re.match(r'^(?:Chuyển|Tách|Hợp nhất|Đánh lại số)\b', text, re.I):
            return 'AMEND', True
    return 'UNRESOLVED', False


# A printed page break inside a quote leaves the gazette's running header
# between two halves of one sentence. It is not payload.
RUNNING_HEADER = re.compile(r'^(?:\d+\s+)?CÔNG BÁO/Số\b[^\n]*$|^CÔNG BÁO/Số\b[^\n]*\s\d+$')
PAGE_NUMBER = re.compile(r'^\d{1,4}$')


HEADER_PAGE = re.compile(r'^(\d{1,4})\s+CÔNG BÁO/Số\b|^CÔNG BÁO/Số\b[^\n]*\s(\d{1,4})$')


def _text(blocks, i):
    return unicodedata.normalize('NFC', blocks[i]['text'].strip())


def _header_pages(blocks, position):
    """Page numbers printed in the running headers next to a block.

    None when no neighbour is a running header; an empty set when a header is
    there but prints no page number to check against.
    """
    pages = None
    for step in (-1, 1):
        i = position + step
        while 0 <= i < len(blocks) and not _text(blocks, i):
            i += step
        if 0 <= i < len(blocks) and RUNNING_HEADER.fullmatch(_text(blocks, i)):
            match = HEADER_PAGE.search(_text(blocks, i))
            pages = (pages or set()) | ({match[1] or match[2]} if match else set())
    return pages


def _page_furniture(blocks, position):
    """A running header, or a bare page number confirmed by one.

    Digits alone are payload ("30" days, a year) unless a neighbouring running
    header prints that same page number. A different number, or a header with
    no page number, keeps the block.
    """
    current = _text(blocks, position)
    if RUNNING_HEADER.fullmatch(current):
        return True
    if not PAGE_NUMBER.fullmatch(current):
        return False
    pages = _header_pages(blocks, position)
    if pages:
        return int(current) in {int(p) for p in pages}
    return pages is not None and position in _page_sequence(blocks)


def _page_sequence(blocks):
    """Bare numbers beside page-less headers that continue the page count.

    Some gazettes print the page number on its own line next to a header that
    has none. Such a number is a page only when the previous or next header
    carries the adjacent page (56, 57, 58). Two numbers around one header
    prove nothing about each other, and one header has one page: when both
    sides could be it, neither is dropped.
    """
    # Computed per call and never cached across requests: it is reached only
    # for digits beside a page-less header, which is rare.
    headers = []  # one {position: number} per running header, in order
    for i in range(len(blocks)):
        text = _text(blocks, i)
        if not RUNNING_HEADER.fullmatch(text):
            continue
        match = HEADER_PAGE.search(text)
        if match:
            headers.append({i: int(match[1] or match[2])})
            continue
        beside = {}
        for step in (-1, 1):
            j = i + step
            while 0 <= j < len(blocks) and not _text(blocks, j):
                j += step
            if 0 <= j < len(blocks) and PAGE_NUMBER.fullmatch(_text(blocks, j)):
                beside[j] = int(_text(blocks, j))
        headers.append(beside)
    pages = set()
    for k, own in enumerate(headers):
        confirmed = set()
        for step in (-1, 1):
            if not 0 <= k + step < len(headers):
                continue
            # A number standing between two headers is not independent evidence.
            other = {n for j, n in headers[k + step].items() if j not in own}
            confirmed |= {i for i, number in own.items() if number + step in other}
        if len(confirmed) == 1:
            pages |= confirmed
    return pages


def _unverified_page_numbers(blocks, refs):
    """Cited bare digits beside a header that prints no page number."""
    positions = {b['source_ref']: i for i, b in enumerate(blocks)}
    return [_text(blocks, positions[r]) for r in refs if r in positions
            and PAGE_NUMBER.fullmatch(_text(blocks, positions[r]))
            and _header_pages(blocks, positions[r]) == set()
            and positions[r] not in _page_sequence(blocks)]


def _never_closes(blocks, start):
    """Whether the curly quote opening a block has no closing mark of its own."""
    if not _text(blocks, start).startswith('“'):
        return False  # Straight quotes do not say which mark closes which.
    depth = 0
    for block in blocks[start:start + 80]:
        for mark in re.findall('[“”]', block['text']):
            depth += 1 if mark == '“' else -1
            if depth == 0:
                return False
    return True


def _closes_later(blocks, position):
    """Whether a curly mark ends a line before the next command begins."""
    for block in blocks[position + 1:position + 80]:
        text = block['text'].strip()
        if ACTION.search(_body(text)) and re.match(r'^(?:Điều\s+\d+|\d+[.)]|[a-zđ]\))\s*', text, re.I):
            return False
        if re.search(r'”\s*[.;]?$', text):
            return True
    return False


# After "1." comes a space, or the text itself when the space was lost ("1.Trước").
LABEL_GAP = r'(?:\s+(?=\S)|(?=[^\W\d]))'
CLAUSE_LINE = re.compile(rf'(?m)^\s*(\d+)\.{LABEL_GAP}')
# Some sources type a double quote as two apostrophes.
OPENING = ('“', '"', "''")
END_QUOTE = re.compile(r"(?:[”\"]\s*[.;]?|''\s*[.;]|(?<=[.;:!?])'')\s*$")


def _inner_quote_ends(joined):
    """A payload opened by a straight quote is still open: the last mark closed a pair inside it."""
    joined = joined.strip().replace("''", '"')
    return joined.startswith('"') and '”' not in joined and '“' not in joined and joined.count('"') % 2 == 1


def _number(text):
    """The number of a "3. …" line, or None."""
    found = re.match(r'^\s*(\d+)\s*[.)]\s', text)
    return int(found[1]) if found else None


def _command_units(text):
    """Units a command replaces or adds, in order. None when its address is not a plain list."""
    head, _, rest = QUOTED_TEXT.sub(' ', text).partition('như sau')
    if not rest.lstrip().startswith(':') or rest.strip(' :') or not ACTION.search(text):
        return None
    head = re.sub(r'\s+được\s+(?:sửa đổi|bổ sung|thay thế).*$', '', _without_history(head), flags=re.I | re.S)
    head = re.sub(r'\s+(?:vào\s+)?sau\s+(?:Điều\s+\d+[a-zđ]?|khoản\s+\d+[a-zđ]?|điểm\s+[a-zđ]\d*)(?!\w)', '', head, flags=re.I)
    return locator_list(re.sub(r'\s+vào\s+(?=(?:khoản|Điều)\b)', ' ', _without_verbs(head), flags=re.I))


def _printed(blocks, index):
    """The payload of a command whose source lost the opening mark, or both marks.

    It starts right under "… như sau:" with the label of the unit the command
    names, or carries no label when one khoản or điểm is replaced. It ends at a
    closing mark that nothing opened, or where S goes on: at its next number.
    When that number could also be the next khoản or Điều of the payload, the
    end is a guess and the command stays without payload.
    """
    keys = _command_units(_body(blocks[index]['text']))
    if not keys:
        return None
    rows = [i for i in range(index + 1, min(index + 81, len(blocks)))
            if blocks[i]['text'].strip() and not _page_furniture(blocks, i)]
    if not rows:
        return None
    first = blocks[rows[0]]['text'].strip()
    article, clause, point = keys[0]
    labels = [rf'Điều\s+{re.escape(article)}(?:\s+mới)?\s*[.:]']
    labels += [rf'{re.escape(point)}\s*[)/]'] if point else [rf'{re.escape(clause)}\s*[.)]'] if clause else []
    labelled = any(re.match(label, first, re.I) for label in labels)
    if first.startswith((*OPENING, '(')) or ACTION.search(_body(first)):
        return None
    if not labelled and (len(keys) != 1 or not clause):
        return None

    own = _number(blocks[index]['text'])
    outer = next((int(re.match(r'\s*Điều\s+(\d+)', blocks[i]['text'], re.I)[1])
                  for i in range(index, -1, -1) if ARTICLE_HEADING.match(blocks[i]['text'])), None)
    used, numbers, articles, closed = [], [], [], False
    for i in rows:
        text = blocks[i]['text']
        heading = re.match(r'^\s*Điều\s+(\d+)[a-zđ]?\s*[.:]', text, re.I)
        number = _number(text)
        if outer is not None and heading and int(heading[1]) == outer + 1 and used:
            if articles and articles[-1] == outer:
                return None
            break
        if own is not None and number == own + 1 and used and ACTION.search(_body(text)):
            if numbers and numbers[-1] == own:
                return None
            break
        if used and ACTION.search(_body(text)) and re.match(r'^\s*(?:Điều\s+\d+|\d+[.)])', text) and re.search(r'như sau\s*:', text):
            return None  # a command out of sequence: where the payload stopped is unknown
        used.append(i)
        if heading and clause and len(used) > 1:
            return None  # another Điều is outside a command that replaces khoản or điểm
        articles += [int(heading[1])] if heading else []
        numbers += [number] if number is not None else []
        joined = '\n'.join(blocks[k]['text'] for k in used)
        marks = joined.replace("''", '"')
        if END_QUOTE.search(text) and (marks.count('”') > marks.count('“') or '”' not in marks and marks.count('"') % 2):
            closed = True
            break
    else:
        return None  # nothing after the payload shows where it ends
    if closed:
        after = next((blocks[k]['text'] for k in range(used[-1] + 1, len(blocks)) if blocks[k]['text'].strip()), None)
        if after is not None and not (ACTION.search(_body(after)) or ARTICLE_HEADING.match(after)
                                      or own is not None and _number(after) == own + 1):
            return None
    value = '\n'.join(blocks[k]['text'] for k in used).strip()
    if closed:
        value = END_QUOTE.sub('', value)
    if not labelled and not _unlabelled_payload(value, bool(point)):
        return None
    return value, list(dict.fromkeys(blocks[k]['source_ref'] for k in used)), used[-1]


def _quoted(blocks, index):
    return _between_marks(blocks, index) or _printed(blocks, index)


def _between_marks(blocks, index):
    # A whole Mục or Chương is far longer than any Điều.
    limit = 200000 if DIVISION.fullmatch(_body(blocks[index]['text'])) else 30000
    fallback = None  # the first line that may close a payload whose own mark is missing
    selected = []
    chunks = []
    used = []
    last = index
    for position in range(index + 1, min(index + 81, len(blocks))):
        text = blocks[position]['text'].strip()
        if not text:
            continue
        if (selected or not chunks) and _page_furniture(blocks, position):
            continue
        if position == index + 1 and re.fullmatch(r'như sau\s*:', text, re.I):
            continue
        # A labelled command naming a document, under a quote that never closes,
        # belongs to S. Do not run on to the end of some later quotation.
        if (selected and re.match(r'^(?:Điều\s+\d+|\d+[.)])\s*', text) and ACTION.search(_body(text))
                and DOC_CODE.search(text) and _never_closes(blocks, blocks.index(selected[0]))):
            return None
        # A new amendment command ends the replacement payload.
        if selected and ACTION.search(_body(text)) and re.match(r'^(?:Điều\s+\d+|\d+[.)])\s*', text) and re.search(r'như sau\s*:', text):
            break
        if not selected and not chunks and not text.startswith(OPENING):
            return None
        if chunks and not selected and not text.startswith(OPENING) and not re.match(r'^\d+(?:\.\d+)?[.)]\s+', text):
            break
        if fallback and re.match(r'^(?:Điều\s+\d+|\d+[.)]|[a-zđ]\))\s*', text, re.I) and ACTION.search(_body(text)):
            break
        selected.append(blocks[position])
        used.append(blocks[position]['source_ref'])
        joined = '\n'.join(b['text'] for b in selected)
        if len(joined) > limit:
            break
        closing = END_QUOTE.search(text)
        if closing and _inner_quote_ends(joined):
            if fallback is None:
                own = text if len(selected) > 1 else re.sub(r"^(?:\"|'')", '', text)
                pair = len(re.findall(r"\"|''", own)) % 2 == 0
                value = joined.strip()[2 if joined.strip().startswith("''") else 1:]
                fallback = ('\n'.join([*chunks, value if pair else END_QUOTE.sub('', value)]), list(used), position)
            continue
        # A line ending in “nhân tạo”. closes that inner quotation, not the
        # payload, as long as the payload has a closing mark of its own later.
        if (closing and joined.lstrip().startswith('“')
                and (joined.count('“') > joined.count('”') and not _never_closes(blocks, blocks.index(selected[0]))
                     if '”' in closing[0]
                     else len(re.findall('[“”"]', joined)) % 2 == 1 and _closes_later(blocks, position))):
            continue
        if closing:
            value = joined.strip()
            if value.startswith(OPENING):
                value = value[2 if value.startswith("''") else 1:]
            value = END_QUOTE.sub('', value)
            chunks.append(value)
            selected = []
            fallback = None
            last = position
            # Continue only for an adjacent labelled replacement block.
            if position + 1 >= len(blocks):
                break
            following = blocks[position + 1]['text'].strip()
            if not re.match(r'^(?:[“"]|\'\')?\d+(?:\.\d+)?[.)]\s+', following) or ACTION.search(_body(following)):
                break
            # "19. Trong Nghị định …" after the payload of command 18 is the next item of S.
            own = _number(blocks[index]['text'])
            clauses = CLAUSE_LINE.findall(value)
            if own is not None and _number(following) == own + 1 and (not clauses or int(clauses[-1]) != own):
                break
    if selected and fallback:
        text, refs, last = fallback
        return text, list(dict.fromkeys(refs)), last
    if not chunks or selected:
        return None
    # Cite only the blocks the payload was read from, so the quote is found in
    # them even when empty paragraphs or a page header sit in between.
    return '\n'.join(chunks), list(dict.fromkeys(used)), last


def _article_replacement_without_heading(text, article, value, content=''):
    """Accept clause-led payload only for an explicit whole-article replacement.

    Preserve the quoted payload verbatim; never manufacture an article title.
    Other article labels, point-led text, and mixed/partial commands still need
    their existing explicit-label checks.
    """
    number = re.escape(article)
    command = rf'(?:Sửa đổi(?P<more>,\s*bổ sung)? Điều\s+{number}|Điều\s+{number}\s+được sửa đổi(?P<added>,\s*bổ sung)?)\s+như sau\s*:\s*'
    found = re.fullmatch(command, text, re.I)
    if not found:
        return False
    # "Sửa đổi, bổ sung" may also print only the khoản it touches. The payload
    # stands for the whole article only when no khoản of V1 is missing from it.
    if (found['more'] or found['added']) and not set(CLAUSE_LINE.findall(content)) <= set(CLAUSE_LINE.findall(value)):
        return False
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if not lines or not re.match(rf'^1\.{LABEL_GAP}', lines[0]):
        return False
    if any(re.match(r'^Điều\s+\d+[a-zđ]?\s*[.:]', line, re.I) for line in lines):
        return False
    labels = [int(match.group(1)) for line in lines
              if (match := re.match(rf'^(\d+)\.{LABEL_GAP}', line))]
    return all(left < right for left, right in zip(labels, labels[1:]))


# Only a numbered grouping command can supply the missing article of a
# lettered child. The article heading of S is never itself a target.
CLAUSE_LIST = (r'(?:các\s+)?khoản\s+(\d+[a-zđ]?'
               r'(?:\s*(?:,|và)\s*(?:khoản\s+)?\d+[a-zđ]?)*)')
PARENT_ARTICLE = re.compile(
    r'(?:Điều\s+(?P<passive>\d+[a-zđ]?)\s+được\s+sửa đổi(?:,\s*bổ sung)?|'
    r'Sửa đổi(?:,\s*bổ sung)?\s+(?:(?:một số (?:điểm, )?khoản của|'
    rf'{CLAUSE_LIST}\s+và bổ sung {CLAUSE_LIST}\s+vào)\s+)?'
    r'Điều\s+(?P<active>\d+[a-zđ]?))\s+như sau\s*:', re.I)
CHILD_UNIT = re.compile(
    r'(?:Sửa đổi(?:,\s*bổ sung)?|Bổ sung)\s+(?:điểm\s+[a-zđ]\d*\s+(?:(?:vào\s+)?sau\s+điểm\s+[a-zđ]\d*\s+)?)?khoản\s+\d+[a-zđ]?'
    r'(?:\s+vào)?(?:\s+sau\s+(?:khoản\s+\d+[a-zđ]?|điểm\s+[a-zđ]\d*(?:\s+khoản\s+\d+[a-zđ]?)?))?\s+như sau\s*:', re.I)
CHILD_COMMAND = re.compile(
    rf'(?:(?:Sửa đổi(?:,\s*bổ sung)?|Bổ sung)\s+{CLAUSE_LIST}|'
    r'(?:Điểm\s+[a-zđ]\s+)?khoản\s+(\d+[a-zđ]?)\s+được sửa đổi(?:,\s*bổ sung)?)'
    r'\s+như sau\s*:', re.I)


POINT_CHILD = re.compile(
    r'(?P<verb>Sửa đổi(?:,\s*bổ sung)?|Bổ sung)\s+điểm\s+(?P<label>[a-zđ])\s+như sau\s*:', re.I)


def _listed_points(text):
    """Read "Sửa đổi, bổ sung điểm d, điểm k và bổ sung điểm m khoản 2 Điều 5 như sau:".

    Returns (article, clause, {point: must be added}) for points of one clause.
    """
    head = re.fullmatch(r'(Sửa đổi(?:,\s*bổ sung)?|Bổ sung)\s+(.+?)\s+như sau\s*:', text, re.I)
    if not head:
        return None
    parts = re.split(r'(?:\s*[,;]|\s+và)\s*bổ sung\s+(?=(?:các\s+)?điểm\s)', head[2], flags=re.I)
    keys = locator_list(', '.join(parts))
    if len(parts) > 2 or not keys or any(not key[2] for key in keys) or len({key[:2] for key in keys}) != 1:
        return None
    added = {key[2] for key in locator_list(parts[1]) or []} if len(parts) == 2 else set()
    if re.match('Bổ sung', head[1], re.I):
        added = {key[2] for key in keys}
    return keys[0][0], keys[0][1], {key[2]: key[2] in added for key in keys}


def _points_all_have_commands(listed, blocks, index):
    """Every listed point has its own command below, so no unit is lost."""
    found = []
    for block in blocks[index + 1:]:
        if ARTICLE_HEADING.match(block['text']) or (CLAUSE_HEADING.match(block['text'])
                                                    and ACTION.search(_body(block['text']))):
            break
        if POINT_HEADING.match(block['text']) and (child := POINT_CHILD.fullmatch(_body(block['text']))):
            found.append(child['label'].casefold())
    return sorted(found) == sorted(listed[2])


def _nested_target(parent, text):
    """Return (article, parent block, clause) that a lettered command inherits."""
    if parent and isinstance(parent[0], tuple):
        (article, clause, points), block = parent
        child = POINT_CHILD.fullmatch(text)
        label = child['label'].casefold() if child else None
        if label not in points or points[label] != child['verb'].casefold().startswith('bổ sung'):
            return None
        return article, block, clause
    child = CHILD_COMMAND.fullmatch(text)
    if not parent:
        return None
    heading, block = parent
    if not child:
        # Under "Sửa đổi, bổ sung Điều 2 như sau:" a child may address any one
        # khoản or điểm of that Điều. A parent that lists units stays strict.
        if heading[2] or not CHILD_UNIT.fullmatch(text):
            return None
        return heading['active'] or heading['passive'], block, None
    if heading[2]:
        # An explicit parent list constrains both the action and its clause numbers.
        allowed = heading[3] if _operation(text)[0] == 'ADD' else heading[2]
        labels = re.compile(r'\d+[a-zđ]?', re.I)
        if not set(labels.findall(child[1] or child[2])) <= set(labels.findall(allowed)):
            return None
    return heading['active'] or heading['passive'], block, None


HEADING_VERB = re.compile(r'\b(?:sửa đổi(?:,\s*bổ sung)?|bổ sung|bãi bỏ|thay thế)\s+', re.I)
# "tên Điều và một số khoản, điểm của" says what kind of change follows, not which unit.
UNNUMBERED = re.compile(r'\b(?:tên(?:\s+gọi)?|tiêu đề|nội dung|một số|các|khoản|điểm|điều|của|và|vào|tại)\b(?!\s+\d)|[,;\s]+', re.I)


def _without_verbs(text):
    """Drop the verbs between listed units, leaving one separator each."""
    return re.sub(r'\s*(?:(?:,|\bvà\b)\s*)*,\s*', ', ', HEADING_VERB.sub(', ', text), flags=re.I).strip(' ,')


TITLE_AND_UNITS = re.compile(
    r'^(?P<verb>Sửa đổi(?:,\s*bổ sung)?|Thay thế)\s+(?:tên(?:\s+gọi)?|tiêu đề)(?:\s+của)?\s+Điều\s+(?P<article>\d+[a-zđ]?)'
    r'\s*(?:,|;|\bvà\b)\s*(?=(?:(?:sửa đổi|bổ sung|bãi bỏ|các)\b[\s,]*)*(?:khoản|điểm)\s[^“”"]*\bĐiều\s+(?P=article)(?!\w))', re.I)


def _heading_units(text):
    """(article, units) of a heading over child commands, or None.

    "Sửa đổi tên Điều và một số điểm của Điều 3" leaves the units to its
    children: units is empty. "Sửa đổi, bổ sung khoản 1, điểm d khoản 2 Điều 8"
    names them all; a title listed with them is the unit (article, "tên", None).
    """
    if QUOTED_TEXT.search(text) or not ACTION.search(text):
        return None
    head = re.split(r'\s*\bnhư sau\b', text, maxsplit=1, flags=re.I)[0]
    head = re.sub(r'\s+được\s+(?:sửa đổi|bổ sung|thay thế).*$', '', head, flags=re.I | re.S)
    # "tên Điều 17 và … khoản 1, khoản 13 Điều 17" names the article twice.
    if title := TITLE_AND_UNITS.match(head):
        head = title['verb'] + ' ' + head[title.end():]
    article = list(LOCATOR.finditer(head))
    if len(article) != 1 or title and title['article'].casefold() != article[0][1].casefold():
        return None
    before = _without_verbs(head[:article[0].start()])
    label = article[0][1].casefold()
    if not UNNUMBERED.sub('', before):
        return label, []
    if re.search(r'\b(?:tên|tiêu đề|một số|nội dung)\b', before, re.I):
        return None
    before = re.sub(r'\s+(?:vào\s+)?sau\s+(?:khoản\s+\d+[a-zđ]?|điểm\s+[a-zđ]\d*)', '', before, flags=re.I)
    keys = locator_list(re.sub(r'\s+vào\s*$', ' ', before).strip(' ,;') + f' Điều {label}')
    if not keys or len({key[0] for key in keys}) != 1:
        return None
    return label, [*([(label, 'tên', None)] if title else []), *keys]


def _child_units(text, article, clause):
    """Units one child command addresses inside the article its heading names.

    An empty list is the article itself (its title). None: not readable as a
    child of that article.
    """
    head = re.split(r'\s*\bnhư sau\b', QUOTED_TEXT.sub(' ', text), maxsplit=1, flags=re.I)[0]
    named = {label.casefold() for label in LOCATOR.findall(head)}
    if named - {article} or re.search(r'\b(?:Phụ lục|Mẫu|Mục|Chương)\s+(?:số\s+)?[\dIVXLC]', head):
        return None
    if re.search(r'\b(?:tên|tiêu đề)(?:\s+gọi)?(?:\s+của)?\s+Điều\b', head, re.I) and not re.search(r'\b(?:khoản|điểm)\s', head, re.I):
        return []
    if re.search(r'\btại\s', head, re.I):  # a phrase command: units stand after "tại"
        head = re.split(r'\btại\s+', head, flags=re.I)[-1]
        head = re.split(r'\s+(?:bằng|thành)\b', head, maxsplit=1, flags=re.I)[0]
    head = re.sub(r'\s+được\s+(?:sửa đổi|bổ sung|thay thế).*$', '', head, flags=re.I | re.S)
    head = _without_verbs(head)
    head = re.sub(r'\s+(?:vào\s+)?sau\s+(?:khoản\s+\d+[a-zđ]?|điểm\s+[a-zđ]\d*(?!\w))', '', head, flags=re.I)
    head = re.sub(r'\bvào\s+(?=khoản)|\s+vào\s*$', ' ', head, flags=re.I)
    head = LOCATOR.sub('', head).strip(' ,;.:')
    if not re.search(r'\bkhoản\s', head, re.I) and clause:
        head += f' khoản {clause}'
    return locator_list(f'{head} Điều {article}')


def _inside(key, outer):
    return all(o is None or k == o for k, o in zip(key, outer))


def _grouped_children(blocks, index, text):
    """{child index: (article, heading block, clause)} under one grouping heading.

    The heading supplies only the address its children leave out. It is dropped
    as a command of its own, so when it names units, its children must address
    exactly those: otherwise a unit would disappear from the report.
    """
    found = _heading_units(text)
    if not found:
        return {}
    article, listed = found
    level = CLAUSE_HEADING if ARTICLE_HEADING.match(blocks[index]['text']) else POINT_HEADING
    clauses = {key[1] for key in listed if key[1] != 'tên'}
    clause = next(iter(clauses)) if len(clauses) == 1 else None
    children, first, payload_end = {}, True, index
    for position in range(index + 1, len(blocks)):
        raw = blocks[position]['text']
        if position <= payload_end or not raw.strip():
            continue
        if ARTICLE_HEADING.match(raw) or level is POINT_HEADING and CLAUSE_HEADING.match(raw):
            break
        command = level.match(raw) and ACTION.search(_body(raw))
        if first and not command:
            return {}
        first = False
        if command:
            children[position] = _child_units(_body(raw), article, clause)
            quote = _quoted(blocks, position)
            payload_end = quote[2] if quote else position
    if listed:
        titled = [(article, 'tên', None)] if (article, 'tên', None) in listed else [None]
        units = [key for keys in children.values() for key in (titled if keys == [] else keys or [None])]
        if (None in units or any(not any(_inside(key, outer) for outer in listed) for key in units)
                or any(not any(_inside(key, outer) for key in units) for outer in listed)):
            return {}
    elif not children or all(units is None for units in children.values()):
        return {}
    return {position: (article, blocks[index], clause)
            for position, units in children.items() if units is not None}


def _full_address(text, parent):
    """Spell out the khoản and Điều a child command leaves to its heading."""
    article, _, clause = parent
    plain = QUOTED_TEXT.sub(lambda m: ' ' * len(m[0]), text)
    end = re.search(r'\s*(?:\s(?:được\s+(?:sửa đổi|bổ sung|thay thế|bãi bỏ)|như sau)\b|[.;:]?\s*$)', plain, re.I)
    if LOCATOR.search(plain[:end.start()]):
        return text
    title = re.search(r'\b(?:tên|tiêu đề)(?:\s+của)?\s+Điều\b', plain[:end.start()], re.I)
    if title:
        return f'{text[:title.end()]} {article}{text[title.end():]}'
    named = re.search(r'\bkhoản\s+\d', re.sub(r'\bsau\s+khoản\s+\d+', '', plain[:end.start()], flags=re.I), re.I)
    address = f' khoản {clause}' if clause and not named else ''
    return f'{text[:end.start()]}{address} Điều {article}{text[end.start():]}'


def _planning_text(text, parent):
    if parent and not LOCATOR.search(QUOTED_TEXT.sub(' ', text)):
        head = re.split(r'\s+như sau\s*:', text, flags=re.I)[0]
        clause = f' khoản {parent[2]}' if parent[2] else ''
        text = f'{head}{clause} Điều {parent[0]} như sau:'
    # "Sửa đổi, bổ sung khoản 3; bổ sung khoản 8 Điều 12" names each verb's units.
    if re.match(r'^Sửa đổi,\s*bổ sung\s+[^;“"]+;\s*bổ sung\s+(?:các\s+)?(?:khoản|điểm)\s', text, re.I):
        return re.sub(r'^Sửa đổi,\s*bổ sung\s+', 'Sửa đổi ', text, flags=re.I)
    # Restrict the combined verb to nested clauses and explicit point lists.
    # Clause lists outside a parent can mix existing and new clauses.
    if parent or re.match(r'^Sửa đổi,\s*bổ sung\s+(?:các\s+)?điểm\s+', text, re.I):
        return re.sub(r'^Sửa đổi,\s*bổ sung\s+', 'Sửa đổi ', text, flags=re.I)
    return text


# PDF conversion can merge "…”; 2. Sửa đổi, bổ sung Điều 2 / “Điều 2. …" into
# one block. Only a labelled command on its own line, followed by an opening
# quote, marks a boundary.
MERGED_COMMAND = re.compile(
    r'(?:^|(?<=[\n\t]))[ \t]*\d+\.\s+(?:Sửa đổi|Bổ sung|Thay thế)\b[^\n“”"]*\n(?=[ \t]*“)', re.I)


# "1. Sửa đổi khoản 2 Điều 3 như sau: “2. …”" in one paragraph.
INLINE_PAYLOAD = re.compile(r'[^“”"]*?\bnhư sau\s*:\s*(?=[“"])', re.I)


# "…thu hồi đất.”          Điều 2. Tổ chức thực hiện": the next article of S on the payload's line.
AFTER_PAYLOAD = re.compile(r'”[ \t\xa0]*[.;]?[ \t\xa0]{3,}(Điều[ \xa0]+\d+\.[ \xa0])')


def _split_merged_commands(blocks):
    """Give each command merged into a block, and its payload, a block of its own.

    Parts are exact slices that keep the source_ref, so every quote is still
    found in S. A command inside an open quotation is payload: a boundary needs
    a closed quote, a colon or nothing before it.
    """
    parts = []
    for block in blocks:
        text, cuts = block['text'], set()
        for match in MERGED_COMMAND.finditer(text):
            before = text[:match.start()].rstrip()
            if before and not re.search(r'(?:”\s*[.;]?|:)$', before):
                continue
            cuts |= {match.start(), match.end()}
        cuts |= {match.start(1) for match in AFTER_PAYLOAD.finditer(text)}
        inline = INLINE_PAYLOAD.match(text)
        if inline and ACTION.search(_body(text)):
            cuts.add(inline.end())
        edges = [0, *sorted(cuts - {0}), len(text)]
        if len(edges) == 2:
            parts.append(block)
            continue
        for number, (start, end) in enumerate(zip(edges, edges[1:]), 1):
            # The newline between two parts comes back when they are joined.
            part = dict(block, text=text[start:end].removesuffix('\n'))
            if number > 1:
                part['part'] = number
            parts.append(part)
    return parts


def instruction_ref(block):
    """The source of a command, as both target lookup and linking cite it."""
    ref = {'document_id': 's', 'source_refs': [block['source_ref']], 'quote': block['text']}
    if 'part' in block:
        ref['part'] = block['part']
    return ref


def _only_groups(blocks, index, text):
    """"Điều 2. Thay thế, bãi bỏ một số quy định" over "1. …": the commands below say everything."""
    if not re.search(r'\bmột số\b', text, re.I) or any(p.search(text) for p in (QUOTED_TEXT, LOCATOR, CLAUSE, POINT, APPENDIX)):
        return False
    levels = [ARTICLE_HEADING, CLAUSE_HEADING, POINT_HEADING]
    level = next((n for n, pattern in enumerate(levels) if pattern.match(blocks[index]['text'])), None)
    child = next((b['text'] for b in blocks[index + 1:] if b['text'].strip()), '')
    return (level is not None and any(pattern.match(child) for pattern in levels[level + 1:])
            and bool(ACTION.search(_body(child))))


def iter_directives(blocks, *, with_scope=False, with_parent=False):
    """Yield the same source-bound directives for lookup and pairwise linking."""
    parent = None
    article_scope = None
    clause_scope = None
    inside_clause = False
    phrase_group = False
    consumed = -1
    grouped = {}
    title, enacted = title_target(blocks), enacted_target(blocks)
    blocks = _split_merged_commands(blocks)
    # The title of S ("Sửa đổi Điều 2 Nghị quyết số …") stands before the recitals
    # and repeats what the articles after them command.
    recitals = next((i for i, b in enumerate(blocks) if re.match(r'^\s*(?:Căn cứ\b|Điều\s+\d)', b['text'], re.I)), 0)
    if not any(ARTICLE_HEADING.match(b['text']) for b in blocks[recitals:]):
        recitals = 0
    for index, block in enumerate(blocks):
        raw, text = block['text'], _body(block['text'])
        if index <= consumed:
            continue
        point = POINT_HEADING.match(raw)
        if not point and raw.strip():
            parent = None
        if ARTICLE_HEADING.match(raw):
            article_scope = (text, block) if ACTION.search(text) else None
            clause_scope = None
            inside_clause = phrase_group = False
        elif CLAUSE_HEADING.match(raw):
            inside_clause = True
            phrase_group = bool(PHRASE_GROUP_HEADING.fullmatch(text))
            clause_scope = None
        if not (ACTION.search(text) or (point and phrase_group and PHRASE.fullmatch(text))):
            continue
        if index < recitals:
            continue
        active_scope = (clause_scope if point and inside_clause else None) or article_scope
        scope, scope_block = active_scope or ('', None)
        # A generic amendment article heading scopes concrete child directives.
        if text.casefold() in {'sửa đổi', 'sửa đổi, bổ sung'}:
            continue
        # A plain repeal has no payload; a quotation under it is something else.
        plain_repeal = _operation(text)[0] == 'REPEAL' and not text.endswith(':')
        quote = None if PHRASE.search(text) or plain_repeal else _quoted(blocks, index)
        if quote:
            consumed = quote[2]
        if (CLAUSE_HEADING.match(raw) and text.endswith(':') and not quote
                and any(_document_hint(text)[:3])):
            # A clause may introduce a different target for its own lettered points.
            clause_scope = (text, block)
        if (re.search(r'một số điều', text, re.I) and not LOCATOR.search(text)) or phrase_group and not point:
            continue
        if not quote and _only_groups(blocks, index, text):
            continue
        if not quote and index not in grouped and (ARTICLE_HEADING.match(raw) or CLAUSE_HEADING.match(raw)):
            children = _grouped_children(blocks, index, text)
            if children:
                grouped.update(children)
                continue
        if CLAUSE_HEADING.match(raw) and not quote and index + 1 < len(blocks):
            match = PARENT_ARTICLE.fullmatch(text)
            child = blocks[index + 1]['text']
            if match and POINT_HEADING.match(child) and _nested_target((match, block), _body(child)):
                parent = (match, block)
                continue
            listed = _listed_points(text)
            if listed and POINT_HEADING.match(child) and _points_all_have_commands(listed, blocks, index):
                parent = (listed, block)
                continue
        if title and not any(_document_hint(text)[:3]) and (
                not any(_document_hint(scope)[:3]) or _misprints(scope, title[0])):
            # Neither the command nor its heading names a document; the title does.
            scope, scope_block = title
        elif not any(_document_hint(text)[:3]) and _names_enacted(scope, enacted):
            _, scope, scope_block = enacted
        directive = block, text, scope, quote
        if with_parent:
            nested = grouped.get(index) or (_nested_target(parent, text) if point else None)
            yield (*directive, scope_block, nested)
            continue
        yield (*directive, scope_block) if with_scope else directive


def _link_whole_phrase(boundary, block, text, scope, base_header, base_numbers, start):
    phrase = WHOLE_PHRASE.fullmatch(text)
    applicability, document, identity_reason = _target_document(text, scope, base_header, base_numbers)
    instruction = instruction_ref(block)
    matches = []
    match_limit_reached = False
    if applicability == 'APPLIES':
        for source in boundary.documents['v1']['blocks']:
            for match in re.finditer(re.escape(phrase['old']),source['text']):
                matches.append((source,match.start(),match.end()))
                if len(matches)>500:
                    match_limit_reached=True
                    break
            if match_limit_reached:
                matches=[]
                break
    items=[];warnings=[]
    for source,left,right in matches or [(None,None,None)]:
        aid=f's:amendment_{start+len(items)+1}'
        item=dict(amendment_id=aid,operation='AMEND',instruction=instruction,
            target_document=document,target_locator='Phạm vi văn bản',target_unit_ids=[],
            applicability='UNRESOLVED',before_text=None,after_text=None,after_basis='UNRESOLVED',
            evidence=[instruction],effect_info=[],context=dict(general_context='',evidence=[],references=[]),
            needs_review=True,review_reason='Chưa xác minh đầy đủ ngữ cảnh và hiệu lực pháp lý.')
        reason=identity_reason
        if applicability!='APPLIES':item['applicability']=applicability
        elif match_limit_reached:reason=('PHRASE_MATCH_LIMIT','Có hơn 500 lần khớp; chưa áp dụng chỉ dẫn này để tránh xử lý quá giới hạn demo.')
        elif source is None:reason=('PHRASE_NOT_FOUND','Không tìm thấy nguyên văn cụm từ cũ trong V1; không tự chuẩn hóa hoặc tạo lần thay giả.')
        else:
            # Choose the deepest uniquely parsed owner of the source block;
            # never duplicate matches at both Article and Clause levels.
            owners=[(sum(v is not None for v in key),unit) for part in [boundary.units['v1'],*(row['units'] for row in boundary.attachments)]
                    for key,values in part.items() for unit in values if source['source_ref'] in unit['source_refs']]
            deepest=max((level for level,unit in owners),default=0)
            owners=[unit for level,unit in owners if level==deepest]
            item['target_locator']=f"{source['source_ref']} · ký tự {left}:{right}"
            item['evidence'].append(dict(document_id='v1',source_refs=[source['source_ref']],quote=source['text']))
            if len(owners)!=1:reason=('PHRASE_OWNER_NOT_UNIQUE','Có lần khớp nhưng chưa xác định duy nhất đơn vị cấu trúc; không tự thay ngoài phạm vi đã xác minh.')
            else:
                item.update(applicability='APPLIES',target_unit_ids=[owners[0]['unit_id']],
                    target_locator=owners[0]['id']+' · '+item['target_locator'],before_text=source['text'],
                    after_text=source['text'][:left]+phrase['new']+source['text'][right:],after_basis='DERIVED')
        if reason:item['review_reason']=reason[1]
        else:reason=('CONTEXT_NOT_CONFIRMED',item['review_reason'])
        warnings.append(issue(*reason,aid));items.append(item)
    return items,warnings


def _phrase_locations(locator):
    """Split explicit body locations while keeping any non-body remainder for review."""
    keys = []
    tail = locator.strip()
    while location := PHRASE_LOCATION.match(tail):
        point = location['point'].casefold() if location['point'] else None
        clauses = [value.casefold() for value in CLAUSE.findall(location['clauses'] or '')]
        if point and len(clauses) != 1:
            return [], locator
        keys.extend((location['article'].casefold(), clause, point) for clause in clauses or [None])
        tail = tail[location.end():]
        separator = LOCATION_SEPARATOR.match(tail)
        if not separator:
            if tail.strip(' .;'):
                return [], locator
            return list(dict.fromkeys(keys)), ''
        tail = tail[separator.end():]
        if NON_BODY_LOCATION.match(tail):
            return list(dict.fromkeys(keys)), tail
    return [], locator


def _link_multiple_phrase_locations(phrase, instruction, units, next_id):
    keys, remainder = _phrase_locations(phrase['locator'])
    if not keys or (len(keys) == 1 and not remainder):
        return None
    items, warnings = [], []
    for key in [*keys, *([None] if remainder else [])]:
        aid = next_id(len(items))
        target_candidates = units.get(key, [])
        target = target_candidates[0] if len(target_candidates) == 1 else None
        locator = (f"Điều {key[0]}" + (f" / khoản {key[1]}" if key[1] else '')
                   + (f" / điểm {key[2]}" if key[2] else '')) if key else remainder
        item = dict(amendment_id=aid, operation='AMEND', instruction=instruction,
                    target_document='v1', target_locator=locator, target_unit_ids=[],
                    applicability='UNRESOLVED', before_text=None, after_text=None,
                    after_basis='UNRESOLVED', evidence=[instruction], effect_info=[],
                    context=dict(general_context='', evidence=[], references=[]), needs_review=True)
        if key is None:
            reason = ('UNSUPPORTED_LOCATOR', 'Chưa hỗ trợ đối chiếu vị trí trong Mẫu hoặc Phụ lục.')
        elif target is None:
            reason = _target_location_issue(target_candidates)
        else:
            item.update(applicability='APPLIES', target_unit_ids=[target['unit_id']])
            item['evidence'].append(dict(document_id='v1', source_refs=target['source_refs'],
                                         quote=target['content']))
            if target['content'].count(phrase['old']) == 1:
                item.update(before_text=target['content'], after_basis='DERIVED',
                            after_text=target['content'].replace(phrase['old'], phrase['new'], 1))
                reason = ('CONTEXT_NOT_CONFIRMED', 'Chưa xác minh đầy đủ ngữ cảnh và hiệu lực pháp lý.')
            else:
                reason = ('PHRASE_NOT_UNIQUE', 'Cụm từ cũ không xuất hiện đúng một lần ở vị trí này.')
        item['review_reason'] = reason[1]
        warnings.append(issue(*reason, aid))
        items.append(item)
    return items, warnings


ADD_ANCHOR = re.compile(r'\bsau\s+(?P<kind>Điều|khoản|điểm)\s+(?P<label>\d+[a-zđ]?|[a-zđ])\b', re.I)


def _new_unit_locator(key, anchor):
    """Spell the address of a unit S adds, with the place S names for it."""
    labels = [('Điều', key[0]), ('khoản', key[1]), ('điểm', key[2])]
    address = ' / '.join(f'{label} {value}' for label, value in labels if value)
    place = f'sau {anchor["kind"]} {anchor["label"]}' if anchor else 'bổ sung'
    return f'{address} ({place})'


def _link_new_unit(item, key, clauses, points, text, quote, v1_units):
    """Compare an added unit against its absence in V1, or say why it cannot be read.

    An added Điều or khoản has no counterpart in V1 — that is the point of
    adding it — so looking the address up in V1 would always fail. It is read
    only when S quotes the new text under its own label and names somewhere in
    V1 to hang it on: the article it is appended to, or the unit it follows.
    """
    if not quote:
        return ('UNSUPPORTED_INSTRUCTION',
                'Chỉ dẫn bổ sung đơn vị mới nhưng chưa có đoạn trích nguyên văn nội dung mới.')
    value, refs, _ = quote
    prefix = rf'^{re.escape(points[0])}(?:[)/]|\.\s)' if points else rf'^{re.escape(clauses[0])}\s*[.)]' if clauses else None
    heading = QUOTED_ARTICLE_HEADING.match(value.strip())
    label_matches = (re.match(prefix, value.strip(), re.I) if prefix
                     else heading and article_heading_label(heading) == key[0])
    if not label_matches:
        return ('QUOTED_TARGET_MISMATCH',
                'Nhãn của nội dung trích dẫn không khớp đơn vị được bổ sung.')
    headings = list(QUOTED_ARTICLE_HEADING.finditer(value))
    peers = (len(headings) != 1 or article_heading_label(headings[0]) != key[0]
             if not clauses and not points else bool(headings))
    if peers:
        # One instruction adds one unit; a second Điều in the payload is out of its scope.
        return ('QUOTED_TARGET_MISMATCH',
                'Đoạn trích chứa thêm đơn vị ngoài phạm vi chỉ dẫn bổ sung.')
    instruction_prefix = re.split(r'\bnhư sau\s*:', QUOTED_TEXT.sub(' ', text), maxsplit=1, flags=re.I)[0]
    anchors = list(ADD_ANCHOR.finditer(instruction_prefix))
    anchor = anchors[0] if anchors else None
    parent = (key[0], key[1], None) if points else (key[0], None, None) if clauses else None
    base = re.fullmatch(r'(?P<number>\d+)[a-zđ]', key[0])
    held = (len(v1_units.get(parent, [])) == 1 if parent
            else bool(base) and len(v1_units.get((base['number'], None, None), [])) == 1)
    if anchor:
        label = anchor['label'].casefold()
        anchor_key = {
            'điều': (label, None, None),
            'khoản': (key[0], label, None),
            'điểm': (key[0], key[1], label),
        }[anchor['kind'].casefold()]
        same_level = anchor_key.count(None) == key.count(None)
        held = len(anchors) == 1 and same_level and len(v1_units.get(anchor_key, [])) == 1
    if not held:
        return ('ADD_POSITION_UNKNOWN',
                'Chỉ dẫn bổ sung đơn vị mới, V1 chưa có đơn vị này là bình thường; demo chưa xác định '
                'được vị trí chèn để so với V1, giữ chỉ dẫn để kiểm tra.')
    item.update(applicability='APPLIES', target_locator=_new_unit_locator(key, anchor),
                before_text='', after_text=value, after_basis='QUOTED')
    item['evidence'].append({'document_id': 's', 'source_refs': refs, 'quote': value})
    return None


def _target_location_issue(targets):
    message = ('Có nhiều vị trí cùng khớp Điều, Khoản hoặc Điểm trong V1.' if targets
               else 'Không tìm thấy Điều, Khoản hoặc Điểm được chỉ dẫn trong V1.')
    return ('TARGET_NOT_UNIQUE', message)


def _aligned_clause(value, article, clause):
    """Strip a contextual article title only for one explicitly matching clause."""
    # PDF conversion can leave a tab, not a newline, between title and clause.
    title, body = (re.split(r'\n|\t(?=\d+[a-zđ]?[.)]\s)', value, maxsplit=1, flags=re.I) + [''])[:2]
    if not re.fullmatch(rf'Điều\s+{re.escape(article)}\s*[.:]\s*.*', title, re.I):
        return value
    labels = re.findall(r'(?im)^\s*(\d+[a-zđ]?)[.)]\s+', body)
    if (labels == [clause] and not re.search(r'(?im)^\s*Điều\s+\d+', body)
            and not CLAUSE.search(title) and not POINT.search(title) and len(LOCATOR.findall(title)) == 1):
        return body
    return value


def _article_body(content, article):
    title, _, body = content.partition('\n')
    if (re.fullmatch(rf'Điều\s+{re.escape(article)}\s*[.:]\s*.*', title, re.I)
            and not re.search(r'\b1\.\s+', title)
            and re.match(rf'^1\.{LABEL_GAP}', body)):
        return body
    return content


LOCATOR_TOKEN = re.compile(r'\b(?:(?P<kind>Điều|khoản|điểm)\s+)?(?P<label>\d+[a-zđ]?|[a-zđ])(?=$|[\s,.;:])', re.I)
LOCATOR_GAP = re.compile(r'\s*(?:[,;]\s*và\b|[,;]|\bvà\b|\bcủa\b)?\s*(?:các\s+)?', re.I)
LOCATOR_END = re.compile(
    r'\s+(?:(?:của|tại)\s+)?(?:Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|Thông\s+tư|Quyết\s+định|văn\s+bản)\b'
    r'|\s+(?:như\s+sau|vào|được\s+(?:sửa\s+đổi|bổ\s+sung|thay\s+thế|bãi\s+bỏ))\b|\s*[.;:]\s*$', re.I)
LIST_GOES_ON = re.compile(r'(?:[,;]|\bvà)\s*(?:các\s+|tại\s+)*(?:Điều|khoản|điểm)\s+(?:\d|[a-zđ]\b)', re.I)


def locator_list(text):
    """Read an explicit list of addresses, e.g. "điểm b khoản 7 Điều 6, khoản 2 Điều 12".

    Vietnamese names a unit from the smallest level up, so a point binds to the
    next khoản and every khoản to the next Điều. A bare label repeats the level
    before it ("các khoản 5, 6, 7 Điều 34"). Anything else between addresses
    (a range "đến", a Mục, a Phụ lục, free text) makes the list unreadable, and
    the caller keeps the instruction for review instead of guessing.
    """
    start = re.search(r'\b(?:Điều|khoản|điểm)\s+(?:\d|[a-zđ]\b)', text, re.I)
    if not start:
        return None
    tail = text[start.start():]
    end = LOCATOR_END.search(tail)
    if end and LIST_GOES_ON.search(tail, end.start()):
        return None  # "tại Điều 3 của Quyết định X và các Điều 5, Điều 7": more units follow
    tail = tail[:end.start()] if end else tail
    keys, points, clauses, kind, position = [], [], [], None, 0
    while position < len(tail):
        gap = LOCATOR_GAP.match(tail, position)
        position = gap.end()
        if position >= len(tail):
            break
        token = LOCATOR_TOKEN.match(tail, position)
        if not token:
            return None
        if token['kind']:
            kind = token['kind'].casefold()
        if kind is None:
            return None
        label = token['label'].casefold()
        if (kind == 'điểm') != bool(re.fullmatch(r'[a-zđ]', label)):
            return None
        if kind == 'điểm':
            # "khoản 1, điểm b khoản 2 Điều 34": a point binds forward, to the
            # next khoản. "khoản 1 điểm b Điều 34" has none left, and is refused.
            points.append(label)
        elif kind == 'khoản':
            clauses.append((label, points))
            points = []
        else:
            if points:
                return None  # "điểm a Điều 3" has no khoản to hold the point
            for clause, clause_points in clauses or [(None, [])]:
                keys.extend((label, clause, point) for point in clause_points or [None])
            clauses = []
        position = token.end()
    if points or clauses or not keys:
        return None
    return list(dict.fromkeys(keys))


def _unmerged(value, labels, mark):
    """Put a listed label on its own line when the source ran two units together ("hộ tịch.3. Việc")."""
    for label in labels[1:]:
        if not re.search(rf'(?im)^\s*{re.escape(label)}{re.escape(mark)}', value):
            places = list(re.finditer(rf'(?<=[.;])[ \t]*(?={re.escape(label)}{re.escape(mark)}\s)', value))
            if len(places) == 1:
                value = value[:places[0].start()] + '\n' + value[places[0].end():]
    return value


def _split_points(value, keys):
    """Points of several khoản, each printed under the lead-in of its own khoản."""
    if len({key[0] for key in keys}) != 1:
        return None
    article, clause, parts, current = keys[0][0], None, {}, None
    for number, line in enumerate(value.strip().splitlines()):
        if number == 0 and re.match(rf'^Điều\s+{re.escape(article)}\s*[.:]', line, re.I):
            continue
        if found := re.match(rf'^\s*(\d+[a-zđ]?)\.{LABEL_GAP}', line, re.I):
            if not line.rstrip().endswith(':'):
                return None  # a khoản with text of its own is changed too
            clause, current = found[1].casefold(), None
        elif found := re.match(r'^\s*([a-zđ])\)\s', line, re.I):
            current = (article, clause, found[1].casefold())
            if current in parts:
                return None
            parts[current] = line
        elif current:
            parts[current] += '\n' + line
        else:
            return None
    return parts if list(parts) == list(keys) else None


def _split_levels(value, keys):
    """Points of one khoản followed by whole khoản: "điểm c khoản 3 và khoản 6, Điều 15"."""
    kinds = [bool(key[2]) for key in keys]
    if (len({key[0] for key in keys}) != 1 or any(not key[1] for key in keys) or kinds != sorted(kinds, reverse=True)
            or len({key[1] for key in keys if key[2]}) != 1):
        return None
    parts, position = [], 0
    for line in value.strip('\n').splitlines():
        found = re.match(rf'^\s*(?:(?P<clause>\d+[a-zđ]?)\.{LABEL_GAP}|(?P<point>[a-zđ])\)\s)', line, re.I)
        expected = keys[position] if position < len(keys) else None
        label = (found['clause'] or found['point']).casefold() if found else None
        if found and expected and bool(expected[2]) == bool(found['point']) and label == (expected[2] or expected[1]):
            parts.append(line)
            position += 1
        elif not parts or found and (found['clause'] or keys[position - 1][2]):
            return None  # a label the command does not list
        else:
            parts[-1] += '\n' + line
    return dict(zip(keys, parts)) if position == len(keys) else None


def _split_payload(value, keys):
    """Give each listed unit its own labelled part of one quoted payload."""
    headings = list(QUOTED_ARTICLE_HEADING.finditer(value.strip()))
    if any(heading.start() or article_heading_label(heading) != keys[0][0] for heading in headings):
        return None  # another Điều in the payload is outside the command
    if len({bool(k[2]) for k in keys}) > 1:
        return _split_levels(value, keys)
    level = 2 if all(k[2] for k in keys) else 1 if all(k[1] and not k[2] for k in keys) else None
    if level == 2 and len({k[1] for k in keys}) > 1:
        return _split_points(value, keys)
    if level is None or len({k[:level] for k in keys}) != 1:
        return None
    lines = _unmerged(value, [k[level] for k in keys], ')' if level == 2 else '.').strip('\n')
    lines = lines.splitlines()
    if lines and re.match(rf'^Điều\s+{re.escape(keys[0][0])}\s*[.:]', lines[0], re.I):
        lines = lines[1:]  # the payload may repeat the article title for context
    if level == 2 and lines and re.match(rf'^\s*{re.escape(keys[0][1])}\s*[.)]\s', lines[0]):
        lines = lines[1:]
    label = re.compile(r'^([a-zđ])\)\s' if level == 2 else rf'^(\d+[a-zđ]?)\s*[.]{LABEL_GAP}', re.I)
    parts = []
    for line in lines:
        found = label.match(line.strip())
        if found:
            parts.append([found[1].casefold(), line])
        elif parts:
            parts[-1][1] += '\n' + line
        else:
            return None
    if [part[0] for part in parts] != [k[level] for k in keys]:
        return None
    return {key: text for key, (_, text) in zip(keys, parts)}


def _added_clauses(key, text, quote, v1_units):
    """"Điều 7 được bổ sung như sau: “7. …”" adds clause 7 to an existing Điều 7."""
    if key[1] or not quote or len(v1_units.get(key, [])) != 1:
        return None
    if not re.fullmatch(rf'(?:Điều\s+{re.escape(key[0])}\s+được\s+bổ\s+sung|Bổ\s+sung\s+Điều\s+{re.escape(key[0])})'
                        r'\s+như\s+sau\s*:', text, re.I):
        return None
    labels = re.findall(r'(?m)^\s*(\d+[a-zđ]?)\s*[.]\s', quote[0])
    keys = [(key[0], label.casefold(), None) for label in labels]
    if not keys or not re.match(r'^\s*\d', quote[0]) or any(v1_units.get(k) for k in keys):
        return None
    return keys


# What a command changes inside the unit it addresses. "Sửa đổi tên Điều 4"
# replaces a title and "Sửa đổi đoạn 2 khoản 1 Điều 3" one paragraph: neither
# payload stands for the whole unit.
UNIT_PART = re.compile(
    r'^(?:Sửa đổi(?:,\s*bổ sung)?|Bổ sung|Thay thế)\s+(?:(?P<title>tên(?:\s+gọi)?|tiêu đề)(?:\s+của)?\s+(?=Điều\s)'
    r'|(?:nội dung\s+(?:của\s+)?)?(?P<part>đoạn|câu|gạch đầu dòng|dòng|ý|phần|cụm từ|từ|tên|tiêu đề)\b)', re.I)


WHOLE_UNIT = re.compile(
    r'(?:Sửa đổi(?:,\s*bổ sung)?\s+(?:điểm\s+[a-zđ]\s*,?\s*)?khoản\s+\d+[a-zđ]?\s*,?\s*Điều\s+\d+[a-zđ]?'
    r'|(?:Điểm\s+[a-zđ]\s*,?\s*)?khoản\s+\d+[a-zđ]?\s*,?\s*Điều\s+\d+[a-zđ]?\s+được\s+sửa đổi(?:,\s*bổ sung)?)'
    r'\s+như sau\s*:.*', re.I | re.S)


def _replaces_whole_unit(text):
    """Whether a command replaces one khoản or điểm, and nothing smaller."""
    return bool(WHOLE_UNIT.fullmatch(text))


def _unlabelled_payload(value, is_point):
    """A replacement printed without the number of the unit it replaces.

    Any label of the same or a higher level means the payload is something else
    (another unit, or several), so it stays for review.
    """
    lines = [line.strip() for line in value.strip().splitlines() if line.strip()]
    label = r'(?:Điều\s+\d|Chương\s|Mục\s|(?:khoản|điểm)\s+\S+\s*[.:)]|\d+[a-zđ]?\s*[.)]' + (r'|[a-zđ]\)' if is_point else '') + ')'
    return (bool(lines) and lines[0][:1].isupper() and not ACTION.search(lines[0])
            and not any(re.match(label, line, re.I) for line in lines)
            and not re.match(r'[a-zđ]\)', lines[0], re.I))


def _reprints_existing(key, text, quote, v1_units):
    """"Điểm c khoản 2 Điều 5 được bổ sung như sau: “c) …”" rewrites a điểm c that V1 already has.

    The payload stands for the whole unit only when every khoản and điểm of V1
    is printed in it; otherwise it may be just the added part.
    """
    targets = v1_units.get(key, [])
    if not quote or len(targets) != 1 or not re.fullmatch(
            r'(?:Điều|Khoản|Điểm)\s[^“”":]*?\bđược\s+bổ\s+sung\s+như\s+sau\s*:', text, re.I):
        return False
    label = rf'{re.escape(key[2])}\)' if key[2] else rf'{re.escape(key[1])}\s*[.)]' if key[1] else rf'Điều\s+{re.escape(key[0])}\s*[.:]'
    labels = [set(re.findall(r'(?im)^\s*(\d+[a-zđ]?\.|[a-zđ]\))\s', value)) for value in (targets[0]['content'], quote[0])]
    return bool(re.match(label, quote[0].strip(), re.I)) and labels[0] <= labels[1]


def _link_target(item, key, text, quote, phrase, supported_operation, v1_units, identified=False):
    """Link one resolved address of V1; return the reason it stays unapplied, if any."""
    reason = None
    locators = [key[0]]
    clauses = [key[1]] if key[1] else []
    points = [key[2]] if key[2] else []
    targets = v1_units.get(key, [])
    part = None if phrase else UNIT_PART.match(text)
    if item['operation'] == 'ADD' and not phrase and _reprints_existing(key, text, quote, v1_units):
        item['operation'], supported_operation = 'AMEND', True
    if part and (part['part'] or not quote or '\n' in quote[0].strip() or clauses or len(targets) != 1):
        if len(targets) == 1:  # The place is known; only the new text is not.
            target = targets[0]
            item.update(applicability='APPLIES', target_locator=target['id'], target_unit_ids=[target['unit_id']])
            item['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'],
                                     'quote': target['content']})
        return ('UNSUPPORTED_UNIT_PART',
                'Chỉ dẫn chỉ sửa một phần của đơn vị (tên, đoạn, câu…); chưa dựng, không coi là thay cả đơn vị.')
    if item['operation'] == 'ADD' and not targets and not phrase:
        reason = _link_new_unit(item, key, clauses, points, text, quote, v1_units)
    elif len(targets) != 1:
        reason = _target_location_issue(targets)
    else:
        target = targets[0]
        item.update(applicability='APPLIES', target_locator=target['id'], target_unit_ids=[target['unit_id']])
        item['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'],
                                 'quote': target['content']})
        # A plain repeal whose target document is named by number removes the whole
        # addressed unit. Any condition, date or exception may narrow it, so
        # those stay unapplied.
        if (item['operation'] == 'REPEAL'
                and re.match(r'^Bãi bỏ\s+(?:quy định tại\s+)?(?:các\s+)?(?:Điều|khoản|điểm)\s', text, re.I)
                and identified
                and not re.search(r'\b(?:trừ|ngoại trừ|riêng|một phần|kể từ|nếu|trong trường hợp|từ ngày|nhưng)\b', text, re.I)):
            item.update(before_text=target['content'], after_basis='ABSENT')
        elif not supported_operation:
            reason = ('UNSUPPORTED_OPERATION', 'Demo chưa hỗ trợ thao tác này; giữ chỉ dẫn và đích, không tự chuyển thành AMEND.')
        else:
            if phrase and target['content'].count(phrase['old']) == 1:
                item.update(before_text=target['content'], after_text=target['content'].replace(phrase['old'], phrase['new'], 1), after_basis='DERIVED')
            elif phrase:
                reason = ('PHRASE_NOT_UNIQUE', 'Cụm từ cũ không xuất hiện đúng một lần ở đích; chưa áp dụng sửa đổi.')
            elif quote:
                value, refs, _ = quote
                if clauses and not points:
                    value = _aligned_clause(value, locators[0], clauses[0])
                prefix = rf'^{re.escape(points[0])}(?:[)/]|\.\s)' if points else rf'^{re.escape(clauses[0])}\.' if clauses else rf'^Điều\s+{re.escape(locators[0])}(?:\s+mới)?\s*[.:]'
                labelled = re.search(prefix, value.strip(), re.I)
                clause_led_article = (not clauses and not points
                    and (_article_replacement_without_heading(text, locators[0], value, target['content'])
                         or (re.fullmatch(r'Sửa đổi Điều\s+' + re.escape(locators[0]) + r'\s+như sau\s*:', text, re.I)
                             and not re.search(r'(?m)^Điều\s+\d+', value)
                             and not re.match(r'^\d+[.)]', value.strip()))))
                # A single unnumbered sentence may replace a numbered clause.
                # Retain only the verified V1 label, never invent a source quotation.
                old_label = re.match(r'^((?:\d+[a-zđ]?\.|[a-zđ]\))\s+)', target['content'], re.I)
                if (clauses and old_label and not part
                        and old_label[1].strip().casefold() == (f'{points[0]})' if points else f'{clauses[0]}.').casefold()
                        and _replaces_whole_unit(text) and _unlabelled_payload(value, bool(points))):
                    item.update(before_text=target['content'], after_text=old_label[1]+value,
                                after_basis='DERIVED')
                    item['evidence'].append({'document_id': 's', 'source_refs': refs, 'quote': value})
                elif not labelled and not clause_led_article:
                    reason = ('QUOTED_TARGET_MISMATCH', 'Nhãn của nội dung trích dẫn không khớp đơn vị đích; chưa hỗ trợ đánh lại số.')
                else:
                    before = target['content']
                    if part:  # only the title line changes
                        before = before.partition('\n')[0]
                    if clause_led_article and _article_replacement_without_heading(text, locators[0], value, target['content']):
                        before = _article_body(before, locators[0])
                    item.update(before_text=before, after_text=value, after_basis='QUOTED')
                    item['evidence'].append({'document_id': 's', 'source_refs': refs, 'quote': value})
            else:
                reason = ('UNSUPPORTED_INSTRUCTION', 'Chưa nhận được một lệnh thay cụm từ hoặc đoạn thay thế trích nguyên văn đóng/mở đầy đủ.')
    return reason


APPENDIX_LABEL = r'(?:[IVXLC]+|\d+)[a-zA-Z]?(?:[./-]\w+)*'
APPENDIX = re.compile(
    rf'\b(?P<kind>Phụ\s+lục|(?:biểu\s+)?mẫu(?:\s+số)?)\s+(?:số\s+)?(?P<labels>{APPENDIX_LABEL}\b(?:\s*(?:,|và)\s*{APPENDIX_LABEL}\b)*)', re.I)


def _appendices(text):
    """(body text, appendix names) of a command that names a Phụ lục or a Mẫu.

    "khoản 2, Điều 18 và Phụ lục 3" changes the body and one appendix, so the
    two can be read apart. "Khoản 2 Điều 3 Phụ lục IV" is an article inside the
    appendix: nothing in it may be looked up in the body, and body is None.
    """
    text = re.split(r'\s+(?:bằng|thành)\s', text, maxsplit=1, flags=re.I)[0]
    text = re.split(r'\s+(?:ban hành\s+)?kèm theo\b', text, maxsplit=1, flags=re.I)[0]
    text = re.sub(r'\s+(?:vào\s+)?sau\s+(?:Phụ\s+lục|mẫu(?:\s+số)?)\s+(?:số\s+)?' + APPENDIX_LABEL + r'(?!\w)', '', text, flags=re.I)
    found = list(APPENDIX.finditer(text))
    if not found:
        return None, []
    names, holder = [], None
    for match in reversed(found):
        labels = re.split(r'\s*(?:,|và)\s*', match['labels'])
        if match['kind'].casefold().startswith('phụ'):
            own = [f'Phụ lục {label}' for label in labels]
            # "Mẫu số 01 tại Phụ lục I": the appendix only says where the forms are.
            forms = re.search(r'\bmẫu(?:\s+số)?\s+(?:số\s+)?[\w/.,\s-]*?\s*(?:tại|của|thuộc)?\s*$', text[:match.start()], re.I)
            holder = own[0] if len(own) == 1 and forms and not re.search(r'(?:[,;]|\bvà)\s*$', text[:match.start()]) else None
            names = ([] if holder else own) + names
        else:
            names = [f'{holder} / Mẫu số {label}' if holder else f'Mẫu số {label}' for label in labels] + names
    first = found[0]
    lead = text[:first.start()]
    if not LOCATOR.search(lead) and not CLAUSE.search(lead) and not POINT.search(lead):
        return '', names
    separated = re.search(r'(?:[,;]|\bvà)\s*(?:các\s+)?$', lead, re.I)
    rest = text[found[-1].end():]
    if not separated or LOCATOR.search(rest):
        return None, names
    return lead[:separated.start()], names


PHRASE_REPEAL = re.compile(
    r'^(?:Bãi bỏ|(?:Lược\s+)?Bỏ)\s+(?:(?:cụm\s+)?từ|nội dung)\s+[“"‘«](?P<old>[^“”"‘’«»]+)[”"’»]\s+(?:quy định\s+)?tại\s+(?P<locator>.+)$',
    re.I | re.S)


def _apply_phrase(content, old, new, side):
    """The unit after the edit, or None unless the old words stand there exactly once."""
    if content.count(old) != 1:
        return None
    found = re.search(rf'(?<!\w){re.escape(old)}(?!\w)', content)
    if not found:
        return None  # only part of a longer word
    if side is None:
        return content[:found.start()] + new + content[found.end():]
    if side == 'trước':
        return content[:found.start()] + new + ('' if new[-1:].isspace() else ' ') + content[found.start():]
    return content[:found.end()] + ('' if re.match(r'[\s,;.:)]', new) else ' ') + new + content[found.end():]


def _link_phrase_edit(item, keys, edit, v1_units):
    """Edit one phrase in each listed unit; every unit is checked on its own."""
    old, new, side, _ = edit
    outputs = []
    for key in keys:
        part = dict(item, operation='AMEND', instruction=dict(item['instruction']), evidence=list(item['evidence']),
                    context=dict(item['context']))
        part['target_locator'] = ' / '.join(f'{kind} {label}' for kind, label in zip(('Điều', 'khoản', 'điểm'), key) if label)
        targets, reason = v1_units.get(key, []), None
        if len(targets) != 1:
            reason = _target_location_issue(targets)
        else:
            target = targets[0]
            part.update(applicability='APPLIES', target_unit_ids=[target['unit_id']])
            part['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'], 'quote': target['content']})
            after = _apply_phrase(target['content'], old, new, side)
            if after is None:
                reason = ('PHRASE_NOT_UNIQUE', 'Cụm từ được chỉ dẫn không xuất hiện đúng một lần ở vị trí này; chưa áp dụng.')
            else:
                part.update(before_text=target['content'], after_text=after, after_basis='DERIVED')
        outputs.append((part, reason))
    return outputs


def _remove_phrase(content, pattern):
    """Drop the phrase; in "A, B, C" the comma that separated it goes too."""
    content = re.sub(rf'(?<=,){pattern.pattern}\s*,', '', content)
    return pattern.sub('', content)


def _link_phrase_repeal(item, keys, old, v1_units):
    """Remove one quoted phrase from each listed unit; the units themselves stay.

    A unit without the exact phrase is held: S and V1 then disagree on wording.
    """
    pattern = re.compile(rf'[ \t]?(?<!\w){re.escape(old.strip())}(?!\w)')
    outputs = []
    for key in keys:
        part = dict(item, operation='AMEND', instruction=dict(item['instruction']), evidence=list(item['evidence']),
                    context=dict(item['context']))
        part['target_locator'] = ' / '.join(f'{kind} {label}' for kind, label in zip(('Điều', 'khoản', 'điểm'), key) if label)
        targets, reason = v1_units.get(key, []), None
        if len(targets) != 1:
            reason = _target_location_issue(targets)
        elif not pattern.search(targets[0]['content']):
            reason = ('PHRASE_NOT_FOUND', 'Không tìm thấy nguyên văn cụm từ bị bãi bỏ ở đơn vị này của V1; cần đối chiếu.')
        else:
            target = targets[0]
            part.update(applicability='APPLIES', target_unit_ids=[target['unit_id']], before_text=target['content'],
                        after_text=_remove_phrase(target['content'], pattern), after_basis='DERIVED')
            part['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'], 'quote': target['content']})
        outputs.append((part, reason))
    return outputs


def _link_phrase_series(item, series, v1_units):
    """One reviewed item per place of every phrase edit; a title or lead-in is edited alone."""
    outputs = []
    for olds, new, side, places in series:
        for key, kind, wording in places:
            part = dict(item, operation='AMEND', instruction=dict(item['instruction']), evidence=list(item['evidence']),
                        context=dict(item['context']))
            if key is None:
                part['target_locator'] = wording
                outputs.append((part, ('UNSUPPORTED_LOCATOR', 'Chưa đối chiếu tên Mục, Chương; cần kiểm tra trực tiếp.')))
                continue
            part['target_locator'] = ' / '.join(f'{name} {label}' for name, label in zip(('Điều', 'khoản', 'điểm'), key) if label)
            targets, reason = v1_units.get(key, []), None
            if len(targets) != 1:
                outputs.append((part, _target_location_issue(targets)))
                continue
            target = targets[0]
            part.update(applicability='APPLIES', target_unit_ids=[target['unit_id']])
            part['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'], 'quote': target['content']})
            line, newline, rest = target['content'].partition('\n')
            before = after = line if kind else target['content']
            for old in olds:
                if new is None:
                    pattern = re.compile(rf'[ \t]?(?<!\w){re.escape(old.strip())}(?!\w)')
                    after = _remove_phrase(after, pattern) if pattern.search(after) else None
                else:
                    after = _apply_phrase(after, old, new, side)
                if after is None:
                    reason = ('PHRASE_NOT_UNIQUE', 'Cụm từ được chỉ dẫn không xuất hiện đúng một lần ở vị trí này; chưa áp dụng.')
                    break
            else:
                if kind == 'lead':
                    before, after = target['content'], after + newline + rest
                part.update(before_text=before, after_text=after, after_basis='DERIVED')
            outputs.append((part, reason))
    return outputs


# "Sửa đổi, bổ sung Mục 9 Chương II như sau:" reprints every Điều of that part.
DIVISION = re.compile(
    r'(?:Sửa đổi(?:,\s*bổ sung)?|Thay thế)\s+(?:toàn bộ\s+)?(?:Mục\s+(?P<section>\d+[a-zđ]?|[IVXLC]+)\b\s*,?\s*(?:(?:của|tại)\s+)?)?'
    r'(?:Chương\s+(?P<chapter>\d+|[IVXLC]+)\b)?(?![^“”":]*\b(?:Điều|khoản|điểm|tên)\s)[^“”":]*?\s*\bnhư sau\s*:', re.I)
DIVISION_HEADING = re.compile(r'^\s*(Mục|Chương|Phần)\s+(\d+[a-zđ]?|[IVXLC]+)\b[\s.:]*(.*)', re.I | re.S)


# A heading on its own line, or run on after the last sentence of the Điều before it.
PRINTED_ARTICLE = re.compile(
    r'(?:^[ \t\xa0]*|(?<=[.;”"])[ \t\xa0]+)(?=Đ)(?:Điều)[ \t\xa0]+(\d+[ \t]*[a-zđ]*)[ \t]*[.](?=\s*[A-ZÀ-ỸĐ])', re.M)


def _division_range(blocks, section, chapter):
    """(start, end, title) of one Mục or Chương in the blocks of V1, or None unless it is unique."""
    found, current, opened = [], None, None
    for index, block in enumerate(blocks):
        heading = DIVISION_HEADING.match(block['text'])
        if not heading or ARTICLE_HEADING.match(block['text']):
            continue
        kind, label = heading[1].casefold(), heading[2].casefold()
        if opened is not None and (kind != 'mục' or section):
            found[opened][1], opened = index, None
        if kind != 'mục':
            current = label if kind == 'chương' else None
        wanted = (kind == 'mục' and label == section and chapter in (None, current)) if section else (kind == 'chương' and label == chapter)
        if wanted:
            title = heading[3]
            follow = blocks[index + 1]['text'] if index + 1 < len(blocks) else ''
            if not title.strip() and not ARTICLE_HEADING.match(follow):
                title = follow
            found.append([index, len(blocks), title])
            opened = len(found) - 1
    return found[0] if len(found) == 1 else None


def _payload_refs(blocks, refs, value):
    """The cited blocks one part of a payload was read from."""
    texts = {block['source_ref']: block['text'] for block in blocks if block['source_ref'] in set(refs)}
    kept = list(refs)
    for drop in (0, -1):
        while len(kept) > 1:
            fewer = kept[1:] if drop == 0 else kept[:-1]
            if value not in '\n'.join(texts[ref] for ref in fewer):
                break
            kept = fewer
    return kept


def _link_division(item, division, quote, documents, v1_units):
    """One item per Điều printed for a replaced Mục or Chương, or None to keep it held.

    A printed Điều that V1 has must stand in that part of V1; one V1 lacks is
    added. An Điều of V1 that S does not reprint, and a changed heading, get an
    item of their own for review.
    """
    section, chapter = (value.casefold() if value else None for value in (division['section'], division['chapter']))
    found = _division_range(documents['v1']['blocks'], section, chapter) if section or chapter else None
    if not found or not quote:
        return None
    start, end, old_title = found
    refs = {block['source_ref'] for block in documents['v1']['blocks'][start:end]}
    old = [key[0] for key, units in v1_units.items() if not key[1] and len(units) == 1 and units[0]['source_refs'][0] in refs]
    value = quote[0]
    headings = list(PRINTED_ARTICLE.finditer(value))
    labels = [article_heading_label(heading) for heading in headings]
    order = [(int(re.match(r'\d+', label)[0]), label) for label in labels]
    top = DIVISION_HEADING.match(value)
    if (not old or not headings or not top or top[2].casefold() != (section or chapter)
            or top[1].casefold() != ('mục' if section else 'chương')
            or any(left >= right for left, right in zip(order, order[1:]))
            or any(v1_units.get((label, None, None)) and label not in old for label in labels)):
        return None
    name = ' '.join(filter(None, (f"Mục {division['section']}" if section else '', f"Chương {division['chapter']}" if chapter else '')))
    copy = lambda: dict(item, operation='AMEND', instruction=dict(item['instruction']), evidence=list(item['evidence']),
                        context=dict(item['context']), target_locator=name)
    outputs = []
    new_title = DIVISION_HEADING.match(value[:headings[0].start()])[3]
    if section and _normalize_identity(new_title) != _normalize_identity(old_title):
        outputs.append((dict(copy(), target_locator=f'Tên {name}'),
                        ('UNSUPPORTED_LOCATOR', 'S đổi tên của phần này; chưa đối chiếu tên Mục, Chương, cần kiểm tra trực tiếp.')))
    bounds = [heading.start() for heading in headings] + [len(value)]
    for label, left, right in zip(labels, bounds, bounds[1:]):
        text = value[left:right].strip()
        evidence = {'document_id': 's', 'source_refs': _payload_refs(documents['s']['blocks'], quote[1], text), 'quote': text}
        part = dict(copy(), applicability='APPLIES', target_locator=f'Điều {label}', after_text=text, after_basis='QUOTED')
        targets = v1_units.get((label, None, None), [])
        if targets:
            target = targets[0]
            part.update(target_locator=target['id'], target_unit_ids=[target['unit_id']], before_text=target['content'])
            part['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'], 'quote': target['content']})
        else:
            part.update(operation='ADD', target_locator=f'Điều {label} (bổ sung vào {name})')
        part['evidence'].append(evidence)
        outputs.append((part, None))
    for label in old:
        if label not in labels:
            target = v1_units[(label, None, None)][0]
            part = dict(copy(), operation='UNRESOLVED', target_locator=target['id'])
            part['evidence'].append({'document_id': 'v1', 'source_refs': target['source_refs'], 'quote': target['content']})
            outputs.append((part, ('UNIT_NOT_REPRINTED', f"S thay {name} nhưng không in lại {target['id']} của V1; cần kiểm tra Điều này còn hay bị bỏ.")))
    return outputs


def _link_listed(item, keys, text, quote, supported_operation, v1_units, identified=False):
    """One instruction naming several units yields one reviewed item per unit.

    A shared quoted payload is split only when its labels are exactly the listed
    units, in order; otherwise every unit stays visible with the mismatch.
    "Sửa đổi, bổ sung" covers both kinds of unit, so a listed unit that V1 has is
    amended and one V1 lacks is added. A repeal needs no payload.
    """
    payload = _split_payload(quote[0], keys) if quote else None
    combined = re.search(r'^Sửa đổi,\s*bổ sung\b|\bđược\s+sửa đổi,\s*bổ sung\s+như sau\s*:', text, re.I)
    outputs = []
    for key in keys:
        part = dict(item, instruction=dict(item['instruction']), evidence=list(item['evidence']),
                    context=dict(item['context']))
        operation, supported = item['operation'], supported_operation
        if combined and not v1_units.get(key):
            operation = 'ADD'
        elif combined:
            operation = 'AMEND'
        part['operation'] = operation
        if operation != 'REPEAL' and quote and payload is None:
            outputs.append((part, ('QUOTED_TARGET_MISMATCH',
                                   'Nội dung trích dẫn không tách đúng theo từng đơn vị được liệt kê.')))
            continue
        unit_quote = (payload[key], quote[1], quote[2]) if payload else quote
        if operation == 'ADD' and v1_units.get(key):
            outputs.append((part, ('ADD_TARGET_EXISTS', 'V1 đã có đơn vị được chỉ dẫn bổ sung.')))
            continue
        outputs.append((part, _link_target(part, key, text, unit_quote, None, supported, v1_units, identified)))
    return outputs


def _mixed_units(text):
    """[(verb, key or None, wording)] of "Sửa đổi, bổ sung khoản 2 và bổ sung khoản 4 của Điều 27 như sau:".

    Each verb governs the units written after it, all of one Điều. A verb over
    something without an address ("địa điểm nộp hồ sơ") keeps its wording and
    has no key. None: the units cannot be told apart.
    """
    if QUOTED_TEXT.search(text):
        return None
    head = re.split(r'\s*\bnhư sau\s*:', text, maxsplit=1, flags=re.I)[0]
    articles = list(LOCATOR.finditer(ADD_ANCHOR.sub(lambda m: ' ' * len(m[0]), head)))
    verbs = list(HEADING_VERB.finditer(head))
    if len(articles) != 1 or len(verbs) < 2 or verbs[0].start() != 0 or verbs[-1].start() > articles[0].start():
        return None
    article, tail, units = articles[0], '', []
    for verb, end in reversed(list(zip(verbs, [*(v.start() for v in verbs[1:]), article.start()]))):
        wording = re.sub(r'(?:[\s,;]|\bvà|\bvào|\bcủa)+$', '', head[verb.end():end], flags=re.I)
        plain = re.sub(r'\bvào\s+(?=khoản)', '', ADD_ANCHOR.sub(' ', wording), flags=re.I)
        kinds = [kind.casefold() for kind in re.findall(r'\b(điểm|khoản)\s+(?:\d|[a-zđ]\b)', plain, re.I)]
        if not kinds:
            if len(re.findall(r'\w+', wording)) < 2:
                return None
            units.insert(0, (verb.group().strip(), None, wording))
            continue
        clause = tail if kinds[-1] == 'điểm' else ''
        if kinds[-1] == 'điểm' and not clause:
            return None
        keys = locator_list(f'{plain} {clause} Điều {article[1]}')
        if not keys or re.sub(r'\b(?:các|điểm|khoản|và|của)\b|\b(?:\d+[a-zđ]?|[a-zđ])\b|[\s,;]', '', plain, flags=re.I):
            return None
        first = re.search(r'\bkhoản\s+\d+[a-zđ]?', plain, re.I)
        tail = first.group() if first else tail
        units[0:0] = [(verb.group().strip(), key, wording) for key in keys]
    keys = [key for _, key, _ in units if key]
    return units if keys and len(set(keys)) == len(keys) else None


def _link_mixed(item, mixed, quote, v1_units, identified):
    """One reviewed item per unit of a command with several verbs, each with its own operation."""
    replaced = [key for verb, key, _ in mixed if key and not re.match('bãi bỏ', verb, re.I)]
    value = quote[0] if quote else None
    if value and any(key is None for _, key, _ in mixed) and replaced:
        # The wording without an address is printed first; the listed units follow it.
        label = rf'{re.escape(replaced[0][2])}\)' if replaced[0][2] else rf'{re.escape(replaced[0][1])}\.'
        start = re.search(rf'(?im)^\s*{label}\s', value)
        value = value[start.start():].lstrip() if start else None
    payload = _split_payload(value, replaced) if value and replaced else None
    outputs = []
    for verb, key, wording in mixed:
        part = dict(item, instruction=dict(item['instruction']), evidence=list(item['evidence']),
                    context=dict(item['context']))
        if key is None:
            part.update(operation='AMEND', target_locator=wording)
            outputs.append((part, ('UNSUPPORTED_LOCATOR', 'Chỉ dẫn không nêu Điều, khoản hoặc điểm của nội dung này; cần kiểm tra trực tiếp.')))
            continue
        address = ' '.join(f'{kind} {label}' for kind, label in zip(('điểm', 'khoản', 'Điều'), reversed(key)) if label)
        anchor = ADD_ANCHOR.search(wording)
        single = sum(other == wording for _, _, other in mixed) == 1
        combined, exists = re.match(r'sửa đổi,', verb, re.I), bool(v1_units.get(key))
        repeal = re.match('bãi bỏ', verb, re.I)
        add = not repeal and (re.match('bổ sung', verb, re.I) or combined and not exists)
        part['operation'] = 'REPEAL' if repeal else 'ADD' if add else 'AMEND'
        part['target_locator'] = ' / '.join(f'{kind} {label}' for kind, label in zip(('Điều', 'khoản', 'điểm'), key) if label)
        if not repeal and payload is None:
            outputs.append((part, ('QUOTED_TARGET_MISMATCH',
                                   'Nội dung trích dẫn không tách đúng theo từng đơn vị được liệt kê.')))
            continue
        if add and exists:
            outputs.append((part, ('ADD_TARGET_EXISTS', 'V1 đã có đơn vị được chỉ dẫn bổ sung.')))
            continue
        command = (f'Bãi bỏ {address}' if repeal else f'Bổ sung {address}{f" {anchor.group()}" if anchor and single else ""} như sau:'
                   if add else f'Sửa đổi {address} như sau:')
        unit_quote = None if repeal else (payload[key], quote[1], quote[2])
        outputs.append((part, _link_target(part, key, command, unit_quote, None, not add, v1_units, identified)))
    return outputs


def _link_appendices(item, named, text, quote, supported_operation, v1_units, identified):
    """One held item per Phụ lục or Mẫu, next to the body units of the same command."""
    body, names = named
    keys = locator_list(body) if body else []
    if body is None or keys is None or (keys and item['operation'] != 'REPEAL'):
        return [(item, ('UNSUPPORTED_LOCATOR',
                        'Vị trí nằm trong Phụ lục hoặc Mẫu; hệ thống chưa đối chiếu nội dung Phụ lục và Mẫu.'))]
    outputs = _link_listed(item, keys, text, quote, supported_operation, v1_units, identified) if keys else []
    for name in names:
        part = dict(item, instruction=dict(item['instruction']), evidence=list(item['evidence']),
                    context=dict(item['context']), target_locator=name)
        outputs.append((part, ('APPENDIX_NOT_COMPARED',
                               f'S thay đổi {name}. Hệ thống chưa đối chiếu nội dung Phụ lục và Mẫu; cần kiểm tra trực tiếp.')))
    return outputs


def _hold_unsourced(item, documents, clauses, warnings):
    """Validate one item; a quote not found verbatim holds that item only.

    Without this, one unreadable payload rejects the report of the whole document.
    """
    try:
        validate_amendment(item, documents, clauses)
        return
    except ValueError as error:
        if 'quote does not match' not in str(error):
            raise
    message = 'Nội dung trích chưa khớp nguyên văn văn bản nguồn; giữ chỉ dẫn để kiểm tra.'
    item.update(applicability='UNRESOLVED', target_unit_ids=[], before_text=None, after_text=None,
                after_basis='UNRESOLVED', evidence=[item['instruction']], needs_review=True, review_reason=message)
    warnings.append(issue('EVIDENCE_NOT_VERBATIM', message, item['amendment_id']))
    validate_amendment(item, documents, clauses)


def _attached_name(title):
    """Pattern for a command naming the attached regulation, not the verb "quy định"."""
    kind = re.sub(r'^qu[yi]\s+', r'qu[yi]\\s+', ' '.join(title.split()).casefold()).replace(' ', r'\s+')
    capital = f'{kind[0].upper()}(?i:{kind[1:]})'
    return re.compile(
        rf'(?i:\b(?:của|tại|trong|bản)\s+(?:bản\s+)?{kind}\b)'
        rf'|\b(?i:sửa đổi|bổ sung|bãi bỏ|thay thế|số|Điều\s+\d+\w*|(?:Chương|Mục|Phần)\s+\w+)\s*,?\s+{capital}\b'
        rf'|(?i:\b{kind}\b[^“”"]*?\b(?:ban\s+hành\s+)?kèm\s+theo\b)')


def _v1_part(boundary, text, scope):
    """The units of V1 a command may touch: the main text, the attached regulation, or both.

    A Quyết định and the Quy định it issues both have an Điều 2. The command
    says which one it means. When it does not, an address found in both keeps
    both candidates, so it is held as not unique instead of guessed.
    """
    main, attached = boundary.units['v1'], boundary.attachments
    if not attached:
        return main

    def named(value):
        value = re.split(r'\bnhư sau\s*:', QUOTED_TEXT.sub(' ', value), maxsplit=1, flags=re.I)[0]
        return [part for part in attached if _attached_name(part['title']).search(value)]

    def joined(parts):
        units = {}
        for part in parts:
            for key, values in part.items():
                units.setdefault(key, []).extend(values)
        return units

    by_text, by_scope = named(text), named(scope)
    if by_text:
        return joined(part['units'] for part in by_text)
    names_document = bool(DOC_CODE.search(QUOTED_TEXT.sub(' ', text)))
    if by_scope and not names_document:
        return joined(part['units'] for part in by_scope)
    everything = joined([main, *(part['units'] for part in attached)])
    kinds = '|'.join(re.sub(r'(?i)^qu[yi]', 'qu[yi]', part['title']).replace(' ', r'\s+') for part in attached)
    if by_scope or re.search(rf'\bban\s+hành\b[^“”"]{{0,40}}?\b(?:{kinds})\b', f'{scope} {text}', re.I):
        return everything
    # Only the document is named: its own articles come first, and an article
    # it does not have can only be one of the attached regulation.
    articles = {key[0] for key in main}
    return {key: main[key] if key in main else values for key, values in everything.items()
            if key in main or key[0] not in articles}


def _mark_attached(item, boundary, part):
    """Say in the locator that this Điều belongs to the attached regulation."""
    if part is boundary.units['v1'] or not item['target_locator'].startswith('Điều '):
        return
    label = LOCATOR.match(item['target_locator'])
    article = label[1].casefold() if label else None
    for attachment in boundary.attachments:
        ids = {unit['unit_id'] for values in attachment['units'].values() for unit in values}
        if item['target_unit_ids']:
            inside = set(item['target_unit_ids']) <= ids
        else:  # a new unit has no id yet: its Điều, or the whole part, places it
            found = [unit['unit_id'] for unit in part.get((article, None, None), [])]
            inside = set(found) <= ids and (found or all(
                unit['unit_id'] in ids for values in part.values() for unit in values))
        if inside and part:
            place, dot, rest = item['target_locator'].partition(' · ')
            item['target_locator'] = f"{place} ({attachment['title'].capitalize()} kèm theo){dot}{rest}"
            return


def link_amendments(boundary, *, verified_base_number=None):
    documents = boundary.documents
    base_header, base_numbers = base_document_numbers(documents['v1']['blocks'])
    if not base_numbers and verified_base_number:
        base_numbers = [verified_base_number]
    items, warnings = [], []

    part = boundary.units['v1']

    def validate_amendment(item, *_):
        _mark_attached(item, boundary, part)
        _hold_unsourced(item, documents, boundary.clauses, warnings)

    for block, text, scope, quote, scope_block, parent in iter_directives(documents['s']['blocks'], with_parent=True):
        if parent:
            text = _full_address(text, parent)
        instruction = instruction_ref(block)
        part = _v1_part(boundary, text, f"{scope or ''} {parent[1]['text'] if parent else ''}")
        scope_evidence = []
        if scope_block is not None and scope_block is not block and analyze_target_hint(text, scope)[3]:
            scope_evidence.append(dict(document_id='s', source_refs=[scope_block['source_ref']],
                                       quote=scope_block['text']))
        if parent:
            article, header, parent_clause = parent
            scope_evidence.append(dict(document_id='s', source_refs=[header['source_ref']],
                                       quote=header['text']))
        if WHOLE_PHRASE.fullmatch(text):
            planned, issues = _link_whole_phrase(boundary,block,text,scope,base_header,base_numbers,len(items))
            for value in planned:
                value['evidence'].extend(scope_evidence)
                validate_amendment(value,documents,boundary.clauses)
            items.extend(planned); warnings.extend(issues)
            continue
        applicability, document, reason = _target_document(text, scope, base_header, base_numbers)
        phrase, edit = PHRASE.fullmatch(text), _phrase_edit(text)
        if phrase and applicability == 'APPLIES':
            multiple = _link_multiple_phrase_locations(
                phrase, instruction, part, lambda offset: f's:amendment_{len(items)+offset+1}')
            if multiple:
                planned, issues = multiple
                for value in planned:
                    value['evidence'].extend(scope_evidence)
                    validate_amendment(value, documents, boundary.clauses)
                items.extend(planned)
                warnings.extend(issues)
                continue
        atomic, article_issue = plan_article_addition(text, quote)
        if atomic is None and article_issue is None:
            planning_text = _planning_text(text, parent) if applicability == 'APPLIES' else text
            atomic = plan(planning_text, quote)
        if atomic is not None:
            planned, issues = link_plans(atomic, instruction=instruction,
                applicability=applicability, document=document, identity_reason=reason,
                units=part, quote=quote, make_issue=issue,
                next_id=lambda offset: f's:amendment_{len(items)+offset+1}')
            for value in planned:
                value['evidence'].extend(scope_evidence)
                validate_amendment(value, documents, boundary.clauses)
            items.extend(planned); warnings.extend(issues)
            continue
        aid = f"s:amendment_{len(items)+1}"
        item = {'amendment_id': aid, 'operation': 'UNRESOLVED', 'instruction': instruction,
                'target_document': '', 'target_locator': text, 'target_unit_ids': [],
                'applicability': 'UNRESOLVED', 'before_text': None, 'after_text': None,
                'after_basis': 'UNRESOLVED', 'evidence': [instruction, *scope_evidence], 'effect_info': [],
                'context': {'general_context': '', 'evidence': [], 'references': []},
                'needs_review': True, 'review_reason': 'Chưa xác minh đầy đủ ngữ cảnh và hiệu lực pháp lý.'}
        text = _without_history(text)
        outputs = None
        identified = applicability == 'APPLIES' and len(target_hint(text, scope)[0]) == 1
        locator_text = QUOTED_TEXT.sub(' ', phrase['locator'] if phrase else text)
        locator_text = re.split(r'\bnhư sau\s*:', locator_text, maxsplit=1, flags=re.I)[0]
        if re.match(r'^Bổ sung\b', text, re.I):
            # "sau Điều 10" says where the new unit goes; it is not a second target.
            locator_text = ADD_ANCHOR.sub(' ', locator_text)
        locators = LOCATOR.findall(locator_text) or ([article] if parent else [])
        clauses, points = CLAUSE.findall(locator_text), POINT.findall(locator_text)
        if parent and parent_clause and not clauses:
            clauses = [parent_clause]
        item['target_document'] = document
        item['operation'], supported_operation = _operation(text)
        if phrase:
            item['operation'], supported_operation = 'AMEND', True
        partial_repeal = item['operation'] == 'REPEAL' and bool(PARTIAL_REPEAL.search(text))
        if partial_repeal:
            item['operation'] = 'UNRESOLVED'
        if applicability != 'APPLIES':
            item['applicability'] = applicability
        elif article_issue:
            reason = article_issue
        elif _needs_series(series := _phrase_series(text)):
            outputs = _link_phrase_series(item, series, part)
        elif (division := DIVISION.fullmatch(text)) and (
                divided := _link_division(item, division, quote, documents, part)):
            outputs = divided
        elif (edit and (edit[2] or not phrase or len(LOCATOR.findall(edit[3])) > 1 or LOCATOR_LIST.search(edit[3]))
              and (keys := locator_list(edit[3]))):
            outputs = _link_phrase_edit(item, keys, edit, part)
        elif (partial_repeal and (removed := PHRASE_REPEAL.match(text))
              and (keys := locator_list(removed['locator']))):
            outputs = _link_phrase_repeal(item, keys, removed['old'], part)
        elif partial_repeal:
            reason = ('UNSUPPORTED_PARTIAL_REPEAL',
                      'Lệnh bãi bỏ một phần nội dung (cụm từ, câu, đoạn) chưa được dựng; '
                      'giữ chỉ dẫn để kiểm tra, không coi là bãi bỏ cả đơn vị.')
        elif (passive := _passive_phrases(text)) and all(places := [locator_list(e[3]) for e in passive]):
            outputs = [output for e, keys in zip(passive, places) for output in _link_phrase_edit(item, keys, e, part)]
        elif PASSIVE_PHRASES.match(text) or re.match(r'^Trong\s', text, re.I):
            item['operation'] = 'AMEND'
            reason = ('UNSUPPORTED_LOCATOR', 'Lệnh thay cụm từ chưa nêu rõ từng Điều, khoản hoặc điểm; giữ chỉ dẫn để kiểm tra.')
        elif (not PHRASE.search(text) and len(re.findall(r'\b(?:sửa đổi|bổ sung|bãi bỏ)\s+',text,re.I)) > 1
              and (mixed := _mixed_units(text))):
            outputs = _link_mixed(item, mixed, quote, part, identified)
        elif not PHRASE.search(text) and len(re.findall(r'\b(?:sửa đổi|bổ sung|bãi bỏ)\s+',text,re.I)) > 1:
            item['operation'] = 'UNRESOLVED'
            reason = ('UNSUPPORTED_COMPOUND_INSTRUCTION', 'Chưa tách chắc chắn thao tác hỗn hợp và nội dung tương ứng; giữ chỉ dẫn để kiểm tra.')
        elif (len(locators) != 1 or len(clauses) > 1 or len(points) > 1 or (points and not clauses)
              or LOCATOR_LIST.search(locator_text)
              or re.search(r'\b(?:Phụ lục|Mẫu số|Tiểu mục|Mục)\s+\w', locator_text, re.I)):
            # "Bãi bỏ cụm từ “…” tại khoản 3, 4 Điều 7" acts on a phrase inside
            # those units, never on the units themselves.
            keys = None if (phrase or re.search(r'\b(?:Phụ lục|Mẫu số|Tiểu mục|Mục)\s+\w', locator_text, re.I)
                            or re.search(r'\b(?:cụm\s+)?từ\s*[“"]', text, re.I)) \
                else locator_list(locator_text)
            if keys and len(keys) > 1:
                outputs = _link_listed(item, keys, text, quote, supported_operation, part, identified)
            elif (named := _appendices(locator_text))[1] and not phrase and not re.search(r'\b(?:cụm\s+)?từ\s*[“"]', text, re.I):
                outputs = _link_appendices(item, named, text, quote, supported_operation, part, identified)
            else:
                reason = ('UNSUPPORTED_LOCATOR', 'Demo cần đúng một Điều, tùy chọn một khoản và một điểm; chưa hỗ trợ nhiều đích.')
        else:
            key = (locators[0].casefold(), clauses[0].casefold() if clauses else None, points[0].casefold() if points else None)
            added = None if phrase or item['operation'] != 'ADD' else _added_clauses(key, text, quote, part)
            if added:
                outputs = _link_listed(item, added, text, quote, supported_operation, part, identified)
            else:
                reason = _link_target(item, key, text, quote, phrase, supported_operation, part, identified)
        for offset, (item, reason) in enumerate(outputs or [(item, reason)]):
            aid = item['amendment_id'] = f"s:amendment_{len(items)+1}"
            if reason:
                item['review_reason'] = reason[1]
                warnings.append(issue(*reason, aid))
            else:
                warnings.append(issue('CONTEXT_NOT_CONFIRMED', item['review_reason'], aid))
            unverified = _unverified_page_numbers(documents['s']['blocks'], quote[1]) if quote else []
            if unverified:
                warnings.append(issue('PAGE_NUMBER_UNVERIFIED',
                                      f"Giữ {', '.join(unverified)} trong nội dung: nằm cạnh tiêu đề Công báo "
                                      'nhưng tiêu đề không in số trang để đối chiếu; cần rà soát.', aid))
            validate_amendment(item, documents, boundary.clauses)
            items.append(item)
    if not items:
        warnings.append(issue('INSTRUCTIONS_NOT_RECOGNIZED', 'Chưa nhận diện được chỉ dẫn thuộc mẫu hỗ trợ; không được kết luận văn bản không có thay đổi.'))
    return items, warnings
