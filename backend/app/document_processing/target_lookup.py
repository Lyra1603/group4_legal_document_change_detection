"""Exact-number lookup for the shared demo. The catalog is local and source-bound."""
import csv
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISREG
import re
import unicodedata

from ..pipeline import PipelineInputError
from .amendment_linker import DOC_CODE, QUOTED_TEXT, analyze_target_hint, base_document_numbers, instruction_ref, iter_directives
from .document_number import identify_document_number, normalize_document_number

# The repository's previously exercised pair. These digests identify the exact
# demo snapshot, never a generally valid legal version or an effective date.
DEMO_AMENDMENT = '0f9a379a16e409430cfb2a4b45d3984d8d045ecf9fc38242a60fe5b952606417'
DEMO_BASE = 'fa8cda22bf5babe3681be68e342944c6a7406576a62777535bd822f84371b594'
DEMO_NUMBER = '22/2019/TT-NHNN'

CIVIL_CATALOG_REL = Path('data/legal-dataset-study/data/ung_vien_dan_su.csv')
_DATE_DMY = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b')
_DATE_YMD = re.compile(r'\b(\d{4})-(\d{1,2})-(\d{1,2})\b')
_DATE_VN = re.compile(r'ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})', re.I)
_PRIOR_AMENDMENT_HINT = re.compile(
    r'(?:đã\s+được\s+sửa\s+đổi,\s*bổ\s+sung|sửa\s+đổi,\s*bổ\s+sung\s+một\s+số\s+điều\s+theo)', re.I)


@dataclass(frozen=True)
class Candidate:
    number: str
    path: Path
    digest: str
    title: str
    date: str
    source: str
    version_note: str
    effective_date: str = ''
    validity_status: str = ''
    issuing_body: str = ''
    field_label: str = ''
    sector: str = ''
    origin: str = 'MANIFEST'

    @property
    def id(self):
        return sha256(f'{self.number}:{self.digest}'.encode()).hexdigest()

    def matches_file(self):
        return self.path.is_file() and file_digest(self.path) == self.digest

    def summary(self):
        return dict(
            id=self.id,
            filename=self.path.name,
            title=self.title,
            document_date=self.date,
            effective_date=self.effective_date,
            validity_status=self.validity_status,
            issuing_body=self.issuing_body,
            source=self.source,
            version_note=self.version_note,
        )


def file_digest(path):
    with path.open('rb') as stream:
        return sha256_stream(stream)


def sha256_stream(stream):
    digest = sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b''):
        digest.update(block)
    return digest.hexdigest()


def parse_vn_date(value):
    if not value:
        return None
    text = unicodedata.normalize('NFC', str(value)).strip()
    for pattern, order in ((_DATE_YMD, 'ymd'), (_DATE_DMY, 'dmy'), (_DATE_VN, 'dmy')):
        match = pattern.search(text)
        if not match:
            continue
        try:
            if order == 'ymd':
                y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
            else:
                d, m, y = int(match.group(1)), int(match.group(2)), int(match.group(3))
            return date(y, m, d)
        except ValueError:
            continue
    return None


HEADER_STOP_LINE = re.compile(
    r'^\s*(?:'
    r'C\u0103n\s+c\u1ee9|X\u00e9t\s+\u0111\u1ec1\s+ngh\u1ecb|Theo\s+\u0111\u1ec1\s+ngh\u1ecb|'
    r'\u0110i\u1ec1u\s+1\b|Ch\u01b0\u01a1ng\s+I\b|'
    r'(?:NGH\u1eca\s+\u0110\u1ecaNH|TH\u00d4NG\s+T\u01af(?:\s+LI\u00caN\s+T\u1ecaCH)?|QUY\u1ebeT\s+\u0110\u1ecaNH|CH\u1ec8\s+TH\u1eca|LU\u1eacT|B\u1ed8\s+LU\u1eacT|PH\u00c1P\s+L\u1ec6NH|NGH\u1eca\s+QUY\u1ebeT)\s*$'
    r')',
    re.I,
)
HEADER_ISSUANCE_DATE_LINE = re.compile(
    r'^\s*(?:(?P<place>[^,\d]{2,40}),\s*)?'
    r'ng\u00e0y\s+(?P<day>\d{1,2})\s*(?:th\u00e1ng\s+|[/\-])\s*(?P<month>\d{1,2})\s*(?:n\u0103m\s+|[/\-])\s*(?P<year>\d{4})'
    r'\s*[.;]?\s*$',
    re.I,
)
CITATION_PREFIX_HINT = re.compile(
    r'\b(?:s\u1ed1|ngh\u1ecb\s+\u0111\u1ecbnh|th\u00f4ng\s+t\u01b0|quy\u1ebft\s+\u0111\u1ecbnh|lu\u1eadt|ph\u00e1p\s+l\u1ec7nh|ch\u1ec9\s+th\u1ecb|c\u0103n\s+c\u1ee9|theo)\b',
    re.I,
)


def extract_document_date(source_blocks):
    """Extract an actual calendar date from a document's issuance header."""
    for block in source_blocks[:12]:
        text = block.get('text', '')
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if HEADER_STOP_LINE.match(line):
                return ''
            segments = [seg.strip() for seg in re.split(r'\t+|\s{3,}', line) if seg.strip()]
            for seg in segments:
                match = HEADER_ISSUANCE_DATE_LINE.match(seg)
                if not match:
                    continue
                place = (match.group('place') or '').strip()
                if place and CITATION_PREFIX_HINT.search(place):
                    continue
                day = int(match.group('day'))
                month = int(match.group('month'))
                year = int(match.group('year'))
                if not 1900 <= year <= 2100:
                    continue
                try:
                    return date(year, month, day).isoformat()
                except ValueError:
                    continue
    return ''


def _load_civil_candidates(root, data_dir, digest_reader):
    csv_path = root / CIVIL_CATALOG_REL
    if not csv_path.is_file():
        return []
    items = []
    directory = csv_path.parent / 'lightrag'
    resolved = directory.resolve()
    with csv_path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            if (row.get('download_status') or '').strip() != 'success':
                continue
            rel_path = (row.get('download_path') or '').strip()
            if not rel_path:
                continue
            path = root / rel_path
            # Most rows share the same parent. Resolve it once, but still check
            # every leaf, including symlinks and Windows reparse points.
            if path.parent == directory:
                path = resolved / path.name
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    continue
                if not S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & FILE_ATTRIBUTE_REPARSE_POINT:
                    path = path.resolve()
                    if not path.is_file():
                        continue
            else:
                path = path.resolve()
                if not path.is_file():
                    continue
            if not path.is_relative_to(data_dir) or path.suffix.lower() != '.docx':
                continue
            try:
                number = normalize_document_number(row.get('so_ky_hieu', ''))
            except ValueError:
                continue
            doc_id = (row.get('id') or '').strip()
            doc_date = (row.get('ngay_ban_hanh') or '').strip()
            eff_date = (row.get('ngay_co_hieu_luc') or '').strip()
            validity = (row.get('tinh_trang_hieu_luc') or '').strip()
            body = (row.get('co_quan_ban_hanh') or '').strip()
            source = f'https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID={doc_id}' if doc_id else rel_path
            note_parts = [f'Kho dân sự (ID {doc_id})' if doc_id else 'Kho dân sự']
            if doc_date:
                note_parts.append(f'ban hành {doc_date}')
            if eff_date:
                note_parts.append(f'hiệu lực {eff_date}')
            note_parts.append('bản gốc từ dữ liệu VBPL (không phải bản hợp nhất)')
            try:
                digest = digest_reader(path)
            except FileNotFoundError:
                continue
            items.append(Candidate(
                number=number,
                path=path,
                digest=digest,
                title=(row.get('title') or '').strip() or path.stem,
                date=doc_date,
                source=source,
                version_note='; '.join(note_parts) + '.',
                effective_date=eff_date,
                validity_status=validity,
                issuing_body=body,
                field_label=(row.get('linh_vuc') or '').strip(),
                sector=(row.get('nganh') or '').strip(),
                origin='CIVIL_CORPUS',
            ))
    return items


def load_catalog(root, *, include_civil_corpus=True, digest_reader=None):
    data = (root / 'data').resolve()
    demo_base = (data / 'raw/case_02/22_2019_TT-NHNN_v1.docx').resolve()
    candidates = [
        Candidate(DEMO_NUMBER, demo_base, DEMO_BASE, 'Thông tư 22/2019/TT-NHNN', '',
                  'data/raw/case_02', 'Bản dùng trong cặp demo đã kiểm chứng.', origin='DEMO_FIXTURE')
    ] if demo_base.is_relative_to(data) else []
    manifest = data / 'manifest.csv'
    if manifest.is_file():
        with manifest.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                if row['role'] != 'BASE':
                    continue
                path = (root / row['local_path']).resolve()
                if not path.is_relative_to(data) or path.suffix.lower() not in {'.docx', '.pdf'}:
                    continue
                try:
                    number = normalize_document_number(row['document_number'])
                except ValueError:
                    continue
                candidates.append(Candidate(
                    number, path, row['sha256'], row['document_title'],
                    row['document_date'], row['source_page_url'], row['content_state_note'],
                    issuing_body=row.get('issuing_body', ''), origin='MANIFEST'
                ))
    deduped = {}
    for candidate in candidates:
        if candidate.matches_file():
            deduped.setdefault(candidate.id, candidate)
    if include_civil_corpus:
        for candidate in _load_civil_candidates(root, data, digest_reader or file_digest):
            deduped.setdefault(candidate.id, candidate)
    return list(deduped.values())


def _evaluate_target(number, instructions, matches, *, fixture, s_date, prior_amendment_numbers=()):
    if not matches:
        return dict(
            document_number=number,
            status='NEEDS_V1',
            selection_reason=f'Kho d\u00e2n s\u1ef1 ch\u01b0a c\u00f3 file c\u1ee7a v\u0103n b\u1ea3n {number}. C\u1ea7n t\u1ea3i l\u00ean b\u1ea3n V1 c\u00f3 s\u1ed1 hi\u1ec7u {number} \u0111\u1ec3 \u0111\u1ed1i chi\u1ebfu.',
            instructions=instructions,
            candidates=[],
        )

    # Filter out candidates issued strictly after S's issuance date
    valid_matches = []
    for entry in matches:
        v1_date = parse_vn_date(entry.date)
        if s_date and v1_date and v1_date > s_date:
            continue
        valid_matches.append(entry)

    if not valid_matches:
        return dict(
            document_number=number,
            status='NEEDS_V1',
            selection_reason=(
                f'C\u00e1c b\u1ea3n {number} trong kho \u0111\u1ec1u ban h\u00e0nh sau ng\u00e0y {s_date.strftime("%d/%m/%Y")} c\u1ee7a S, '
                f'kh\u00f4ng th\u1ec3 d\u00f9ng l\u00e0m phi\u00ean b\u1ea3n V1 tr\u01b0\u1edbc s\u1eeda \u0111\u1ed5i. C\u1ea7n b\u1ed5 sung b\u1ea3n V1 ban h\u00e0nh tr\u01b0\u1edbc S.'
            ),
            instructions=instructions,
            candidates=[],
        )

    # 1. Verified demo fixture (e.g. case_02)
    if fixture and number == DEMO_NUMBER and len(valid_matches) == 1 and valid_matches[0].digest == DEMO_BASE:
        return dict(
            document_number=number,
            status='AUTO_MATCH',
            selection_reason='Kh\u1edbp ch\u00ednh x\u00e1c b\u1ea3n V1 m\u1eabu \u0111\u00e3 ki\u1ec3m ch\u1ee9ng theo checksum.',
            instructions=instructions,
            candidates=[valid_matches[0].summary()],
        )

    # 2. Multiple candidates with the same document number -> never guess
    if len(valid_matches) > 1:
        return dict(
            document_number=number,
            status='NEEDS_CONFIRMATION',
            selection_reason=(
                f'T\u00ecm th\u1ea5y {len(valid_matches)} \u1ee9ng vi\u00ean mang s\u1ed1 hi\u1ec7u {number} trong kho. '
                'C\u1ea7n ng\u01b0\u1eddi d\u00f9ng x\u00e1c nh\u1eadn \u0111\u00fang c\u01a1 quan ban h\u00e0nh / phi\u00ean b\u1ea3n tr\u01b0\u1edbc s\u1eeda \u0111\u1ed5i.'
            ),
            instructions=instructions,
            candidates=[entry.summary() for entry in valid_matches],
        )

    # 3. Single unverified candidate -> always NEEDS_CONFIRMATION (never auto-select)
    only = valid_matches[0]
    quotes_text = ' '.join(
        f"{ins.get('quote', '')} {ins.get('scope_quote', '')}" for ins in instructions
    )
    has_prior_amendment = bool(prior_amendment_numbers) or bool(_PRIOR_AMENDMENT_HINT.search(quotes_text))
    prior_label = ', '.join(prior_amendment_numbers)

    if has_prior_amendment:
        prior_detail = f' theo {prior_label}' if prior_label else ''
        reason = (
            f'T\u00ecm th\u1ea5y 1 b\u1ea3n g\u1ed1c {number} trong kho, nh\u01b0ng S n\u00eau v\u0103n b\u1ea3n n\u00e0y \u0111\u00e3 \u0111\u01b0\u1ee3c s\u1eeda \u0111\u1ed5i, b\u1ed5 sung tr\u01b0\u1edbc \u0111\u00f3{prior_detail}. '
            'B\u1ea3n trong kho l\u00e0 b\u1ea3n g\u1ed1c (ch\u01b0a h\u1ee3p nh\u1ea5t), c\u1ea7n ng\u01b0\u1eddi d\u00f9ng x\u00e1c nh\u1eadn ho\u1eb7c b\u1ed5 sung V1 tr\u01b0\u1edbc khi \u0111\u1ed1i chi\u1ebfu.'
        )
    elif only.origin == 'CIVIL_CORPUS' or 'kh\u00f4ng ph\u1ea3i b\u1ea3n h\u1ee3p nh\u1ea5t' in only.version_note.casefold():
        reason = (
            f'T\u00ecm th\u1ea5y 1 b\u1ea3n g\u1ed1c {number} (ban h\u00e0nh {only.date}) trong kho VBPL (kh\u00f4ng ph\u1ea3i b\u1ea3n h\u1ee3p nh\u1ea5t); '
            'ch\u01b0a x\u00e1c minh \u0111\u00e2y l\u00e0 phi\u00ean b\u1ea3n ngay tr\u01b0\u1edbc S. Vui l\u00f2ng x\u00e1c nh\u1eadn ho\u1eb7c b\u1ed5 sung V1 tr\u01b0\u1edbc khi \u0111\u1ed1i chi\u1ebfu.'
        )
    else:
        reason = (
            f'T\u00ecm th\u1ea5y 1 \u1ee9ng vi\u00ean {number} trong kho nh\u01b0ng ch\u01b0a \u0111\u01b0\u1ee3c x\u00e1c minh l\u00e0 phi\u00ean b\u1ea3n ngay tr\u01b0\u1edbc S. '
            'Vui l\u00f2ng x\u00e1c nh\u1eadn \u1ee9ng vi\u00ean n\u00e0y tr\u01b0\u1edbc khi \u0111\u1ed1i chi\u1ebfu.'
        )

    return dict(
        document_number=number,
        status='NEEDS_CONFIRMATION',
        selection_reason=reason,
        instructions=instructions,
        candidates=[only.summary()],
    )



# Local authorities can issue distinct documents under the same number.
_LOCAL_AUTHORITY = re.compile(
    r'(?P<body>ủy ban nhân dân|uỷ ban nhân dân|ubnd|hội đồng nhân dân|hđnd)\s+'
    r'(?P<level>tỉnh|thành phố|huyện|quận|xã|phường|thị xã|thị trấn)\s+'
    r'(?P<name>[^\W_]+(?:[ \t]+[^\W_]+){0,5})',
    re.I,
)
# "của Ủy ban nhân dân tỉnh" without a name.
_BARE_LOCAL_AUTHORITY = re.compile(
    r'(?P<body>ủy ban nhân dân|uỷ ban nhân dân|ubnd|hội đồng nhân dân|hđnd)\s+'
    r'(?P<level>tỉnh|thành phố|huyện|quận|xã|phường|thị xã|thị trấn)\b', re.I)
# A title broken over two paragraphs can end inside the name: "của Ủy ban nhân".
_CUT_AUTHORITY = re.compile(r'(?:(?:ủy|uỷ)(?:\s+ban(?:\s+nhân)?)?|hội(?:\s+đồng(?:\s+nhân)?)?)\s*$', re.I)
# One place name, several spellings: "Hoà/Hòa Bình", "Đăk/Đắk Nông".
_SPELLINGS = {'oà': 'òa', 'oá': 'óa', 'oả': 'ỏa', 'oã': 'õa', 'oạ': 'ọa', 'uỷ': 'ủy', 'uý': 'úy',
              'đăk': 'đắk', 'đắc': 'đắk', 'lăk': 'lắk', 'lắc': 'lắk', 'cạn': 'kạn'}
_CITED_ISSUER = re.compile(r'^\s*,?\s*(?:của|do|(?:được\s+)?ban\s+hành\s+bởi)\s+', re.I)
_CITED_DATE = re.compile(
    r'^\s*,?\s*ngày\s+(?:\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{4}|\d{1,2}/\d{1,2}/\d{4})',
    re.I,
)
_CENTRAL_AUTHORITY = re.compile(
    r'^(?:bộ\s+(?:tư pháp|tài chính|nội vụ|công an|quốc phòng|công thương|y tế|'
    r'giáo dục và đào tạo|thông tin và truyền thông|giao thông vận tải|xây dựng|'
    r'tài nguyên và môi trường|kế hoạch và đầu tư|nông nghiệp và phát triển nông thôn)|'
    r'ngân hàng nhà nước(?: việt nam)?|'
    r'chính phủ|thủ tướng chính phủ|quốc hội|ủy ban thường vụ quốc hội)\b',
    re.I,
)
_CENTRAL_ISSUER_TITLE = re.compile(r'^(?:bộ trưởng (?=bộ )|thống đốc (?=ngân hàng nhà nước\b))', re.I)


def _local_issuer(value):
    text = ' '.join(unicodedata.normalize('NFC', value).split())
    text = re.split(r'\bcộng hoà\b|\bcộng hòa\b', text, maxsplit=1, flags=re.I)[0]
    text = re.sub(r'(?<=\w)\s*[-–]\s*(?=\w)', ' ', text)
    match = _LOCAL_AUTHORITY.match(text)
    if not match:
        return ''
    names = []
    for word in match['name'].split():
        if not (word[0].isupper() or word.isdecimal()):
            break
        names.append(word.casefold())
    if not names:
        return ''
    name = ' '.join(names)
    for spelling, usual in _SPELLINGS.items():
        name = re.sub(spelling + r'\b', usual, name)
    return f'{_body(match)} {match["level"].casefold()} {name}'


def _body(match):
    return 'UBND' if match['body'].casefold() in {'ủy ban nhân dân', 'uỷ ban nhân dân', 'ubnd'} else 'HĐND'


def _own_authority(value, s_issuer):
    """Read "Ủy ban nhân dân tỉnh" as the province that issued S, or ''.

    A province amending its own decision leaves its name out. This only fills in
    the name S states about itself; V1 must still show the same authority. A
    decision of a huyện citing "tỉnh" says nothing about which one, so no guess.
    """
    bare = _BARE_LOCAL_AUTHORITY.match(' '.join(unicodedata.normalize('NFC', value).split()))
    own = re.fullmatch(r'(?:UBND|HĐND) (tỉnh|thành phố|huyện|quận|xã|phường|thị xã|thị trấn) (.+)', s_issuer or '')
    if not bare or not own or bare['level'].casefold() != own[1]:
        return ''
    return f'{_body(bare)} {own[1]} {own[2]}'


def _issuer(value):
    local = _local_issuer(value)
    if local:
        return local
    text = ' '.join(unicodedata.normalize('NFC', value).split())
    # Compare officeholder titles in S with the institution named in a V1 header.
    match = _CENTRAL_AUTHORITY.match(_CENTRAL_ISSUER_TITLE.sub('', text))
    return match[0].casefold().removesuffix(' việt nam') if match else ''


def _citation_identity(number, citations, s_issuer=''):
    issuers, dates = set(), set()
    unrecognized_issuer = False
    for text in citations:
        # A quotation can itself contain a document number being edited.
        target_text = QUOTED_TEXT.sub(' | ', text)
        for code in DOC_CODE.finditer(target_text):
            if normalize_document_number(code.group()) != number:
                continue
            suffix = target_text[code.end():]
            issued = _CITED_DATE.match(suffix)
            if issued:
                value = parse_vn_date(issued.group())
                if value:
                    dates.add(value)
                suffix = suffix[issued.end():]
            issuer_prefix = _CITED_ISSUER.match(suffix)
            if issuer_prefix:
                issuer_text = suffix[issuer_prefix.end():]
                issuer = _issuer(issuer_text) or _own_authority(issuer_text, s_issuer)
                if issuer:
                    issuers.add(issuer)
                elif not _CUT_AUTHORITY.match(issuer_text):
                    unrecognized_issuer = True
                # Some citations give the authority before the date.
                prefix = re.match(r'^[^,;:.\d]{1,100}?(?=\s*,?\s*ngày\s+\d)', issuer_text, re.I)
                date_after = _CITED_DATE.match(issuer_text[prefix.end():]) if prefix else None
                if date_after and (value := parse_vn_date(date_after[0])):
                    dates.add(value)
    return issuers, dates, unrecognized_issuer


_LEVEL_WORDS = frozenset('tỉnh thành phố huyện quận xã phường thị trấn'.split())


def _pretty_issuer(issuer):
    """Read back a normalized issuer with its place name capitalized again."""
    words = issuer.split()
    return ' '.join(word if index == 0 or word in _LEVEL_WORDS else word.capitalize()
                    for index, word in enumerate(words))


def cited_identity(number, instructions):
    """Issuers and dates that S's own instructions state for a target's number."""
    issuers, dates, unrecognized_issuer = _citation_identity(
        number, (ins.get('scope_quote', ins.get('quote', '')) for ins in instructions or []))
    return {'issuers': issuers, 'dates': dates, 'unrecognized_issuer': unrecognized_issuer}


def identity_conflict(number, instructions, issuing_body='', date_value=''):
    """Say how a record contradicts the identity S states for a target, or return ''.

    The V1 lookup drops a catalog entry whose issuer or date conflicts with the
    citation; a record that is only metadata has to pass the same comparison
    before it can stand as evidence about the target.
    """
    cited = cited_identity(number, instructions)
    if cited['unrecognized_issuer']:
        return (f'S nêu cơ quan ban hành của {number} nhưng hệ thống chưa xác minh được tên cơ quan '
                'đó nên chưa đối chiếu được với bản ghi danh mục')
    record_issuer = _issuer(issuing_body or '')
    if _conflicts(record_issuer, cited['issuers']):
        return (f'chỉ dẫn của S nêu cơ quan ban hành {", ".join(_pretty_issuer(i) for i in sorted(cited["issuers"]))} '
                f'còn bản ghi danh mục ghi {issuing_body.strip()}')
    if cited['issuers'] and issuing_body and not record_issuer:
        return (f'chưa đọc được cơ quan ban hành trong bản ghi danh mục ({issuing_body.strip()}) '
                f'để đối chiếu với chỉ dẫn của S ({", ".join(_pretty_issuer(i) for i in sorted(cited["issuers"]))})')
    record_date = parse_vn_date(date_value)
    if _conflicts(record_date, cited['dates']):
        return (f'chỉ dẫn của S nêu ngày ban hành '
                f'{", ".join(d.strftime("%d/%m/%Y") for d in sorted(cited["dates"]))} '
                f'còn bản ghi danh mục ghi {record_date.strftime("%d/%m/%Y")}')
    return ''


def _unverified_cited_issuer(number):
    return (f'S nêu cơ quan ban hành của {number} nhưng hệ thống chưa xác minh được. '
            'Cần làm rõ cơ quan ban hành trong chỉ dẫn của S trước khi đối chiếu V1.')


def _conflicts(value, expected):
    return bool(value and expected and value not in expected)


def _enacting_issuer(blocks):
    """The authority on the line of its own just before "Căn cứ ...", or ''.

    Many source files lost the letterhead but keep "ỦY BAN NHÂN DÂN TỈNH X".
    """
    for block in blocks[:20]:
        for line in block['text'].splitlines():
            line = unicodedata.normalize('NFC', line.strip())
            if re.match(r'Căn\s+cứ|Xét\s+đề\s+nghị|Theo\s+đề\s+nghị|Điều\s+1\b', line, re.I):
                return ''
            if line.isupper() and _LOCAL_AUTHORITY.match(line):
                return _local_issuer(line)
    return ''


def _header_issuer(blocks):
    return _letterhead_issuer(blocks) or _enacting_issuer(blocks)


def _letterhead_issuer(blocks):
    previous = ''
    for block in blocks[:12]:
        for line in block['text'].splitlines():
            if HEADER_STOP_LINE.match(line):
                return ''
            # The authority and locality can be on successive header lines.
            segment = re.split(r'\t+|\s{3,}', line.strip(), maxsplit=1)[0]
            issuer = _issuer(segment) or _issuer(previous + ' ' + segment)
            if issuer:
                return issuer
            previous = segment
    return ''


def verify_comparison_base(base, amendment, catalog=None, *, expected_number=None,
                           verified_number=None):
    """Check identity evidence in S before diffing the selected V1."""
    entries = None

    def get_entries():
        nonlocal entries
        if entries is None:
            entries = tuple(catalog() if callable(catalog) else catalog or ())
        return entries

    actual = verified_number or base_identity(base, get_entries)
    if expected_number and actual != expected_number:
        message = (f'File có số hiệu {actual}, đích yêu cầu {expected_number}.' if actual else
                   f'Chưa xác minh được số hiệu của file. Hãy bổ sung bản có số hiệu {expected_number}.')
        raise PipelineInputError('V1_IDENTITY_MISMATCH', message)
    if not actual:
        return actual

    citations = []
    for _, text, scope, _, _ in iter_directives(amendment.tree['source_blocks'], with_scope=True):
        numbers, _, _, used_scope = analyze_target_hint(text, scope)
        if numbers == [actual]:
            citations.append(scope if used_scope else text)
    issuers, dates, unrecognized_issuer = _citation_identity(
        actual, citations, _header_issuer(amendment.tree['source_blocks']))
    if unrecognized_issuer:
        raise PipelineInputError('V1_ISSUER_UNVERIFIED', _unverified_cited_issuer(actual))
    if len(issuers) > 1 or len(dates) > 1:
        raise PipelineInputError('V1_IDENTITY_AMBIGUOUS',
                                 'Chỉ dẫn cùng số hiệu nêu khác cơ quan hoặc ngày ban hành. Cần xác định đích.')
    is_local = bool(re.search(r'/(?:QĐ|NQ)-(?:UBND|HĐND|UB)$', actual))
    s_date = parse_vn_date(extract_document_date(amendment.tree['source_blocks']))
    if not (issuers or dates or is_local or s_date):
        return actual

    catalog_matches = [entry for entry in get_entries() if entry.number == actual]
    digest = file_digest(base.document.path) if catalog_matches else None
    matching_upload = [entry for entry in catalog_matches if entry.digest == digest]
    blocks = base.tree['source_blocks']
    observed = {_header_issuer(blocks), *(_issuer(entry.issuing_body) for entry in matching_upload)} - {''}
    observed_dates = {parse_vn_date(extract_document_date(blocks)),
                      *(parse_vn_date(entry.date) for entry in matching_upload)} - {None}
    if any(_conflicts(issuer, issuers) for issuer in observed):
        raise PipelineInputError('V1_IDENTITY_MISMATCH',
                                 f'Cơ quan ban hành của V1 không khớp chỉ dẫn của S về {actual}.')
    if any(_conflicts(issued, dates) for issued in observed_dates):
        raise PipelineInputError('V1_IDENTITY_MISMATCH',
                                 f'Ngày ban hành của V1 không khớp chỉ dẫn của S về {actual}.')
    if s_date and any(issued > s_date for issued in observed_dates):
        raise PipelineInputError('V1_ISSUED_AFTER_S',
                                 f'V1 {actual} ban hành sau ngày {s_date:%d/%m/%Y} của S.')
    if expected_number and dates and not observed_dates:
        raise PipelineInputError('V1_IDENTITY_UNVERIFIED',
                                 f'Chưa xác minh được ngày ban hành của V1 {actual} theo chỉ dẫn của S.')
    if issuers and not observed and (expected_number or is_local):
        raise PipelineInputError('V1_IDENTITY_UNVERIFIED',
                                 f'Chưa xác minh được cơ quan ban hành của V1 {actual}.')

    known_issuers = {_issuer(entry.issuing_body) for entry in catalog_matches} - {''}
    if not issuers and len(known_issuers) > 1:
        # A date only disambiguates if it is known for the uploaded file and
        # the remaining catalogue candidates identify a single authority.
        applicable = [entry for entry in catalog_matches
                      if not _conflicts(parse_vn_date(entry.date), dates)]
        possible_issuers = {_issuer(entry.issuing_body) for entry in applicable}
        if (not dates or not observed_dates or len(possible_issuers) != 1
                or '' in possible_issuers or any(not parse_vn_date(entry.date) for entry in applicable)
                or (observed and not observed.issubset(possible_issuers))):
            raise PipelineInputError('V1_IDENTITY_AMBIGUOUS',
                                     f'Có nhiều cơ quan dùng số hiệu {actual}. Chưa đủ căn cứ phân biệt đích.')
    return actual


def index_candidates(catalog):
    by_number = {}
    for entry in catalog:
        by_number.setdefault(entry.number, []).append(entry)
    return by_number


def discover_targets(parsed, catalog, *, by_number=None):
    if by_number is None:
        by_number = index_candidates(catalog)
    fixture = file_digest(parsed.document.path) == DEMO_AMENDMENT
    s_date_iso = extract_document_date(parsed.tree['source_blocks'])
    s_date = parse_vn_date(s_date_iso)
    s_issuer = _header_issuer(parsed.tree['source_blocks'])

    groups, prior_by_target, unresolved = {}, {}, []
    for block, text, scope, _, scope_block in iter_directives(parsed.tree['source_blocks'], with_scope=True):
        codes, names, prior_codes, used_scope = analyze_target_hint(text, scope)
        source = instruction_ref(block)
        if used_scope and scope_block and scope_block is not block:
            source['scope_ref'] = scope_block['source_ref']
            source['scope_quote'] = scope_block['text']
        if prior_codes:
            source['prior_amendment_numbers'] = prior_codes
        if len(codes) != 1:
            if len(codes) > 1:
                detail_reason = (
                    f"Ch\u1ec9 d\u1eabn n\u00eau \u0111\u1ed3ng th\u1eddi {len(codes)} s\u1ed1 hi\u1ec7u v\u0103n b\u1ea3n ({', '.join(codes)}) "
                    "m\u00e0 kh\u00f4ng t\u00e1ch b\u1ea1ch r\u00f5 v\u0103n b\u1ea3n \u0111\u00edch v\u00e0 v\u0103n b\u1ea3n s\u1eeda \u0111\u1ed5i trung gian; gi\u1eef tr\u1ea1ng th\u00e1i m\u01a1 h\u1ed3 \u0111\u1ec3 ki\u1ec3m tra th\u1ee7 c\u00f4ng."
                )
                reason_code = 'AMBIGUOUS_TARGET'
            else:
                detail_reason = 'Ch\u01b0a x\u00e1c \u0111\u1ecbnh \u0111\u01b0\u1ee3c s\u1ed1 hi\u1ec7u v\u0103n b\u1ea3n \u0111\u00edch trong ch\u1ec9 d\u1eabn ho\u1eb7c c\u00e2u d\u1eabn.'
                reason_code = 'TARGET_NUMBER_UNKNOWN'
            unresolved.append(dict(
                instruction=source,
                mentioned_numbers=codes,
                mentioned_names=names,
                reason=reason_code,
                detail_reason=detail_reason,
            ))
            continue
        number = codes[0]
        groups.setdefault(number, []).append(source)
        if prior_codes:
            bucket = prior_by_target.setdefault(number, [])
            for p_code in prior_codes:
                if p_code not in bucket:
                    bucket.append(p_code)

    targets = []
    for number, instructions in groups.items():
        issuers, dates, unrecognized_issuer = _citation_identity(
            number, (ins.get('scope_quote', ins['quote']) for ins in instructions), s_issuer)
        matches = by_number.get(number, [])
        compatible = [
            entry for entry in matches
            if not _conflicts(_issuer(entry.issuing_body), issuers)
            and not _conflicts(parse_vn_date(entry.date), dates)
        ]
        target = _evaluate_target(number, instructions, compatible, fixture=fixture and not unrecognized_issuer,
                                  s_date=s_date, prior_amendment_numbers=prior_by_target.get(number, []))
        if matches and not compatible:
            target['selection_reason'] = f'Các bản {number} trong kho có ngày hoặc cơ quan ban hành khác chỉ dẫn của S.'
        target['cited_issuer_status'] = ('UNVERIFIED' if unrecognized_issuer else
                                        'RECOGNIZED' if issuers else 'NOT_STATED')
        if unrecognized_issuer:
            target['selection_reason'] = _unverified_cited_issuer(number)
        targets.append(target)
    return dict(
        amendment_document=dict(
            filename=parsed.document.filename,
            document_date=s_date_iso,
        ),
        targets=targets,
        unresolved=unresolved,
        issues=[] if groups or unresolved else ['INSTRUCTIONS_NOT_RECOGNIZED'],
    )


def base_identity(parsed, catalog):
    """Use the V1 header, or verified bytes of a catalog document without a header."""
    header, numbers = base_document_numbers(parsed.tree['source_blocks'])
    if not numbers:
        try:
            number, _ = identify_document_number(header)
        except ValueError:
            return None
        if number:
            numbers = [number]
    if numbers:
        return numbers[0] if len(numbers) == 1 else None

    digest = file_digest(parsed.document.path)
    entries = catalog() if callable(catalog) else catalog
    identities = {entry.number for entry in entries if entry.digest == digest}
    return next(iter(identities)) if len(identities) == 1 else None

