"""Exact-number lookup for the shared demo. The catalog is local and source-bound."""
import csv
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
import re
import unicodedata

from .amendment_linker import base_document_numbers, iter_directives, target_hint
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


def extract_document_date(blocks):
    """Extract issuance date from the header blocks of S (before title/Căn cứ/Điều 1)."""
    pre_title_lines = []
    header_lines = []
    hit_title = False
    for block in blocks[:25]:
        text = block.get('text', '')
        if re.match(r'^\s*(?:Căn\s+cứ\b|Điều\s+\d+[a-zđ]?\s*[.:]|Chương\s+[IVXLCDM\d]+\b)', text, re.I):
            break
        if re.match(r'^\s*(?:Bộ\s+luật|Luật|Nghị\s+định|Thông\s+tư|Nghị\s+quyết|Quyết\s+định|Chỉ\s+thị)\b', text, re.I):
            hit_title = True
        if not hit_title:
            pre_title_lines.append(text)
        header_lines.append(text)
    parsed = parse_vn_date('\n'.join(pre_title_lines)) or parse_vn_date('\n'.join(header_lines))
    return parsed.isoformat() if parsed else ''


def _load_civil_candidates(root, data_dir):
    csv_path = root / CIVIL_CATALOG_REL
    if not csv_path.is_file():
        return []
    items = []
    with csv_path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            if (row.get('download_status') or '').strip() != 'success':
                continue
            rel_path = (row.get('download_path') or '').strip()
            if not rel_path:
                continue
            path = (root / rel_path).resolve()
            if not path.is_relative_to(data_dir) or path.suffix.lower() != '.docx' or not path.is_file():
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
            items.append(Candidate(
                number=number,
                path=path,
                digest=file_digest(path),
                title=(row.get('title') or '').strip() or path.stem,
                date=doc_date,
                source=source,
                version_note='; '.join(note_parts) + '.',
                effective_date=eff_date,
                validity_status=validity,
                issuing_body=body,
                origin='CIVIL_CORPUS',
            ))
    return items


def load_catalog(root, *, include_civil_corpus=True):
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
    if include_civil_corpus:
        candidates.extend(_load_civil_candidates(root, data))

    deduped = {}
    for candidate in candidates:
        if not candidate.matches_file():
            continue
        # Prefer verified manifest/demo entry when identical file bytes appear in both
        if candidate.id not in deduped or deduped[candidate.id].origin == 'CIVIL_CORPUS':
            deduped[candidate.id] = candidate
    return list(deduped.values())


def _evaluate_target(number, instructions, matches, *, fixture, s_date):
    if not matches:
        return dict(
            document_number=number,
            status='NEEDS_V1',
            selection_reason=f'Kho dân sự chưa có file của văn bản {number}. Cần tải lên bản V1 có số hiệu {number} để đối chiếu.',
            instructions=instructions,
            candidates=[],
        )

    # Filter out candidates issued strictly after S's issuance date
    valid_matches = []
    excluded_after_s = []
    for entry in matches:
        v1_date = parse_vn_date(entry.date)
        if s_date and v1_date and v1_date > s_date:
            excluded_after_s.append(entry)
        else:
            valid_matches.append(entry)

    if not valid_matches:
        return dict(
            document_number=number,
            status='NEEDS_V1',
            selection_reason=(
                f'Các bản {number} trong kho đều ban hành sau ngày {s_date.strftime("%d/%m/%Y")} của S, '
                f'không thể dùng làm phiên bản V1 trước sửa đổi. Cần bổ sung bản V1 ban hành trước S.'
            ),
            instructions=instructions,
            candidates=[],
        )

    # 1. Verified demo fixture
    if fixture and number == DEMO_NUMBER and len(valid_matches) == 1 and valid_matches[0].digest == DEMO_BASE:
        return dict(
            document_number=number,
            status='AUTO_MATCH',
            selection_reason='Khớp chính xác bản V1 mẫu đã kiểm chứng theo checksum.',
            instructions=instructions,
            candidates=[valid_matches[0].summary()],
        )

    # 2. Multiple candidates with the same document number -> never guess
    if len(valid_matches) > 1:
        return dict(
            document_number=number,
            status='NEEDS_CONFIRMATION',
            selection_reason=(
                f'Tìm thấy {len(valid_matches)} ứng viên mang số hiệu {number} trong kho. '
                'Cần người dùng xác nhận đúng cơ quan ban hành / phiên bản trước sửa đổi.'
            ),
            instructions=instructions,
            candidates=[entry.summary() for entry in valid_matches],
        )

    # 3. Single candidate: verify version basis before S
    only = valid_matches[0]
    v1_date = parse_vn_date(only.date)
    quotes_text = ' '.join(ins.get('quote', '') for ins in instructions)
    has_prior_amendment = bool(_PRIOR_AMENDMENT_HINT.search(quotes_text))

    if has_prior_amendment:
        reason = (
            f'Tìm thấy 1 bản gốc {number} trong kho, nhưng chỉ dẫn của S cho thấy văn bản này đã qua sửa đổi, '
            'bổ sung trước đó. Cần xác nhận bản gốc này có đủ căn cứ làm V1 hay cần bản hợp nhất.'
        )
        status = 'NEEDS_CONFIRMATION'
    elif 'not a consolidated or verified immediately-before-s version' in only.version_note.casefold():
        reason = (
            f'Tìm thấy 1 bản {number} trong danh mục mẫu nhưng chưa được xác minh là phiên bản ngay trước S. '
            'Vui lòng xác nhận trước khi đối chiếu.'
        )
        status = 'NEEDS_CONFIRMATION'
    elif s_date and v1_date and v1_date <= s_date:
        reason = (
            f'Tìm thấy duy nhất 1 bản {number} (ban hành {only.date}) có thời điểm trước văn bản sửa đổi S '
            f'(ban hành {s_date.strftime("%d/%m/%Y")}) và không ghi nhận sửa đổi trung gian trong chỉ dẫn.'
        )
        status = 'AUTO_MATCH'
    else:
        reason = (
            f'Tìm thấy 1 bản {number} trong kho nhưng thiếu đủ căn cứ ngày ban hành giữa S và V1 để tự chốt phiên bản. '
            'Vui lòng xác nhận ứng viên này.'
        )
        status = 'NEEDS_CONFIRMATION'

    return dict(
        document_number=number,
        status=status,
        selection_reason=reason,
        instructions=instructions,
        candidates=[only.summary()],
    )


def discover_targets(parsed, catalog):
    by_number = {}
    for entry in catalog:
        by_number.setdefault(entry.number, []).append(entry)
    fixture = file_digest(parsed.document.path) == DEMO_AMENDMENT
    s_date_iso = extract_document_date(parsed.tree['source_blocks'])
    s_date = parse_vn_date(s_date_iso)

    groups, unresolved = {}, []
    for block, text, scope, _ in iter_directives(parsed.tree['source_blocks']):
        codes, names = target_hint(text, scope)
        source = dict(document_id='s', source_refs=[block['source_ref']], quote=block['text'])
        if len(codes) != 1:
            unresolved.append(dict(instruction=source, mentioned_numbers=codes, mentioned_names=names,
                                   reason='AMBIGUOUS_TARGET' if len(codes) > 1 else 'TARGET_NUMBER_UNKNOWN'))
            continue
        number = codes[0]
        groups.setdefault(number, []).append(source)

    targets = [
        _evaluate_target(number, instructions, by_number.get(number, []), fixture=fixture, s_date=s_date)
        for number, instructions in groups.items()
    ]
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
    identities = {entry.number for entry in catalog if entry.digest == digest}
    return next(iter(identities)) if len(identities) == 1 else None

