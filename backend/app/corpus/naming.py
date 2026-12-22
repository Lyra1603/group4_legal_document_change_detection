"""Corpus DOCX naming and exact suffix lookup for numeric IDs, UUIDs and hhtquyetdinh IDs."""
from pathlib import Path
import re

_ID = re.compile(r'-(\d+|hhtquyetdinh_\d+|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$', re.I)


def parse_dataset_id(filename, known_ids=None):
    """Prefer the longest exact registered suffix when legacy IDs are possible."""
    path = Path(filename)
    if path.suffix.lower() != '.docx':
        return None
    stem = path.stem
    if known_ids is not None:
        return next((stem[i+1:] for i, c in enumerate(stem)
                     if c == '-' and stem[i+1:] in known_ids), None)
    match = _ID.search(stem)
    return match[1] if match else None


def source_html_id(filename):
    """Legacy vbpl-<id>.html input, separate from the DOCX suffix convention."""
    path = Path(filename)
    if path.suffix.lower() == '.html' and path.stem.startswith('vbpl-'):
        return path.stem[5:]
    return None


def matching_docx(directory, identity):
    return sorted(p for p in directory.glob("*.docx")
                  if parse_dataset_id(p.name, (identity,)) == identity)


def dataset_docx_filename(number, dataset_id):
    """Human-readable number + unchanged dataset ID; cap names for deep Windows checkouts."""
    from backend.app.document_processing.document_number import is_missing_document_number, normalize_document_number
    identity = str(dataset_id)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', identity):
        raise ValueError('Invalid dataset ID for DOCX filename')
    stem = 'khong-so' if is_missing_document_number(number) else normalize_document_number(number).replace('/', '_').replace(' ', '_')
    suffix = '-' + identity + '.docx'
    available = 100 - len(suffix)
    if len(stem) > available:
        stem = stem[:available - 1] + '~'
    return stem + suffix
