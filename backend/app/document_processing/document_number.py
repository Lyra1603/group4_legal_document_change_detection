"""Nhận diện số ký hiệu của chính văn bản và đặt tên đầu ra an toàn Windows.

Không lấy số hiệu đầu tiên trong phần căn cứ/nội dung sửa đổi làm số hiệu của S.
HTML/PDF thiếu số hiệu tiếp tục tìm bằng chứng có nhãn; luồng dataset có thể
dùng tên dự phòng theo ID. Không tự đoán từ dẫn chiếu hoặc sửa metadata gốc.
"""
from pathlib import Path
import re
import unicodedata

# Recognition grammar, not a declaration of legal validity. Historical punctuation
# is preserved; the source and raw value accompany every resolved number.
_SYMBOL = r'[A-ZĐ][A-ZĐ0-9]*(?:[.&][A-ZĐ0-9]+)*(?:\s*-\s*[A-ZĐ0-9]+(?:[.&][A-ZĐ0-9]+)*)*'
_SERIAL = r'[0-9]{1,7}(?:\.[0-9]{1,4})?[A-Z]?(?:-[0-9]{1,4})?'
_NUMBER = rf'{_SERIAL}(?:\s*/\s*(?:[0-9]{{4}}\s*/\s*)?|\s*-\s*|[ \t]+){_SYMBOL}(?:\s*/\s*{_SYMBOL})*'
_EXACT = re.compile(rf'(?:{_NUMBER}|[0-9]{{1,7}})', re.IGNORECASE | re.ASCII)
_TYPE = r'(?:Văn\s+bản\s+hợp\s+nhất|Thông\s+tư\s+liên\s+tịch|Bộ\s+luật|Luật|Nghị\s+định|Thông\s+tư|Nghị\s+quyết|Quyết\s+định|Pháp\s+lệnh|Sắc\s+lệnh|Chỉ\s+thị|Công\s+văn|Lệnh)'
_PREFIX = re.compile(rf'^(?:(?:{_TYPE})\s+(?:số\s*[:：]?\s*)?|(?:Số\s+(?:ký\s*hiệu|hiệu)|Ký\s*hiệu|Số)\s*[:：]?\s*)', re.I)
_END = r'(?![\w/\-&]|\.[\w])'
_LABEL = re.compile(rf'(?:^|\n)[ \t]*(?:(?:Luật|Pháp\s+lệnh)\s+)?(?:Số\s*[:：]|Số\s+(?:ký\s*hiệu|hiệu)\s*[:：]?|Ký\s*hiệu\s*[:：]?)[ \t\n]*({_NUMBER}|[0-9]{{1,7}}){_END}', re.I)
_TITLE = re.compile(rf'^\s*{_TYPE}\s+(?:số\s*[:：]?\s*)?({_NUMBER}|[0-9]{{1,7}}){_END}', re.I)
_MISSING = {'', 'không số', 'không có', 'không có số', 'khôngsố'}


def is_missing_document_number(value):
    return value is None or unicodedata.normalize('NFC', str(value)).strip().casefold() in _MISSING


def normalize_document_number(value):
    """Clean wrappers; preserve number, leading zeros and historical separators."""
    original = value
    if not isinstance(value, str):
        raise ValueError(f'Số ký hiệu không hợp lệ: {original!r}.')
    value = unicodedata.normalize('NFC', value).strip()
    value = value.translate(str.maketrans({'–': '-', '—': '-', '‑': '-', '−': '-'}))
    value = value.strip("'\"‘’“” ")
    value = _PREFIX.sub('', value, count=1).strip().strip("'\"‘’“” ")
    # Only a year annotation and terminal punctuation; arbitrary notes are NOT removed.
    value = re.sub(r'\s*\(năm\s+[0-9]{4}\)\s*$', '', value, flags=re.I).rstrip('.').strip()
    value = re.sub(r'\s+', ' ', value)
    if (re.search(r'[^A-Za-zĐđ0-9/ .&-]', value)
            or re.search(r'\.(?:docx?|pdf|html?|rtf|exe|csv|txt)$', value, re.I)
            or not _EXACT.fullmatch(value.upper())):
        raise ValueError(f'Số ký hiệu không hợp lệ: {original!r}. Ví dụ: 84/2026/TT-BXD.')
    value = re.sub(r'\s*([/\-&.])\s*', r'\1', value)
    return re.sub(r'[ \t]+', ' ', value).upper()


def identify_document_number(text='', *, title='', metadata=(), provided=None):
    """Resolve own-document identity; retain raw evidence; never resolve conflicts by guessing."""
    evidence, invalid = [], []

    def add(value, origin):
        if is_missing_document_number(value):
            if value is not None:
                evidence.append({'raw_value': value, 'value': None, 'source': origin, 'status': 'missing'})
            return
        try:
            normalized = normalize_document_number(value)
        except ValueError as error:
            invalid.append(error)
            evidence.append({'raw_value': value, 'value': None, 'source': origin, 'status': 'unusable'})
            return
        evidence.append({'raw_value': value, 'value': normalized, 'source': origin,
                         'status': 'unchanged' if value == normalized else 'normalized'})

    if provided is not None:
        add(provided, 'provided_metadata')
    for value in metadata:
        add(value, 'html_metadata')
    header = unicodedata.normalize('NFC', text[:12000])
    header = re.split(r'(?:^|\n)\s*(?:Căn\s+cứ\b|Điều\s+[0-9]+[a-zđ]?\s*[.:]|Chương\s+[IVXLCDM0-9]+\b)', header, maxsplit=1, flags=re.I)[0]
    header = header.translate(str.maketrans({'–': '-', '—': '-', '‑': '-', '−': '-'}))
    for match in _LABEL.finditer(header):
        add(match.group(1), 'document_header')
    match = _TITLE.match(unicodedata.normalize('NFC', title))
    if match:
        add(match.group(1), 'document_title')
    candidates = {item['value'] for item in evidence if item['value'] is not None}
    if len(candidates) > 1:
        raise ValueError('Số ký hiệu mơ hồ/xung đột giữa các nguồn: ' + ', '.join(sorted(candidates)))
    # Bad metadata may be replaced only by an explicit own-document HTML/header value.
    if not candidates and invalid:
        raise invalid[0]
    return (next(iter(candidates)) if candidates else None), evidence


def resolve_docx_output(source, output_path, number, output_dir=None):
    """Mặc định đặt cạnh nguồn; '/' -> '_', không tự thêm hậu tố khi trùng."""
    if output_path is not None and output_dir is not None:
        raise ValueError('Chọn tên đầu ra thủ công hoặc --output-dir, không dùng đồng thời.')
    if output_path is not None:
        output = Path(output_path)
    else:
        if not number:
            raise ValueError('Không xác định được số ký hiệu của văn bản. Cung cấp --document-number từ metadata đã đối chiếu hoặc tên đầu ra thủ công.')
        safe = normalize_document_number(number).replace('/', '_')
        output = (Path(output_dir) if output_dir is not None else Path(source).parent) / (safe + '.docx')
    if output.suffix.lower() != '.docx':
        raise ValueError('Đầu ra phải là .docx.')
    return output


def dataset_docx_filename(number, dataset_id):
    """Human-readable number + unchanged dataset ID; cap names for deep Windows checkouts."""
    identity = str(dataset_id)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', identity):
        raise ValueError('Invalid dataset ID for DOCX filename')
    stem = 'khong-so' if is_missing_document_number(number) else normalize_document_number(number).replace('/', '_').replace(' ', '_')
    suffix = '-' + identity + '.docx'
    available = 100 - len(suffix)
    if len(stem) > available:
        stem = stem[:available - 1] + '~'
    return stem + suffix
