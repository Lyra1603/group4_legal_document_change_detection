"""Offline, read-only source audit; only the audit CSV is written."""
from pathlib import Path
import sys
import argparse
import csv
import json
from collections import Counter
from datetime import datetime, timezone
import re
import tempfile

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import read_csv as read_rows, sha256_bytes

ROOT = Path(__file__).resolve().parents[2]
from backend.app.document_processing.document_number import identify_document_number, is_missing_document_number, normalize_document_number
from backend.app.corpus.naming import source_html_id
from backend.app.document_processing.html_content import parse_html_content, html_identity_text

FIELDS = ['id', 'title', 'metadata_number', 'html_number', 'check_status', 'html_evidence', 'html_filename', 'html_sha256', 'checked_at', 'verified_number', 'verification_source', 'review_note']
MANUAL = ['verified_number', 'verification_source', 'review_note']


def run(args):
    metadata = {row['id']: row for row in read_rows(args.metadata)}
    candidates = {row['id'] for row in read_rows(args.candidates)}
    previous = {row['id']: row for row in read_rows(args.output)} if args.output.exists() else {}
    files = {}
    for path in args.html_dir.glob('vbpl-*.html'):
        identity = source_html_id(path)
        if identity and identity.isdecimal() and identity in candidates:
            files[identity] = path
    ids = sorted(candidates if args.all_candidates else files, key=int)
    if not ids:
        raise ValueError('No candidate HTML files found; output was not changed.')
    now = datetime.now(timezone.utc).isoformat()
    results = dict(previous)
    for identity in ids:
        source = metadata.get(identity)
        if source is None:
            raise ValueError('Candidate ID missing from metadata: ' + identity)
        raw = source.get('so_ky_hieu', '')
        row = dict.fromkeys(FIELDS, '')
        row.update(id=identity, title=source.get('title', ''), metadata_number=raw, checked_at=now)
        row.update({key: previous.get(identity, {}).get(key, '') for key in MANUAL})
        path = files.get(identity)
        if path is None:
            row['check_status'] = 'HTML_NOT_AVAILABLE'
        else:
            data = path.read_bytes()
            row.update(html_filename=path.name, html_sha256=sha256_bytes(data))
            try:
                _, body, _, _ = parse_html_content(data.decode('utf-8-sig'))
                number, evidence = identify_document_number(html_identity_text(body))
                row['html_number'] = number or ''
                row['html_evidence'] = json.dumps(evidence, ensure_ascii=False)
                missing = is_missing_document_number(raw)
                try:
                    normalized = None if missing else normalize_document_number(raw)
                except ValueError:
                    row['check_status'] = 'METADATA_INVALID'
                else:
                    row['check_status'] = ('BOTH_MISSING' if missing else 'HTML_MISSING') if not number else ('METADATA_MISSING' if missing else ('MATCH' if normalized == number else 'CONFLICT'))
            except (ValueError, UnicodeError) as error:
                row['check_status'] = 'HTML_CHECK_ERROR'
                row['html_evidence'] = str(error)
        results[identity] = row
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8-sig', newline='', dir=args.output.parent, delete=False) as stream:
        temporary = Path(stream.name)
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(results[key] for key in sorted(results, key=int))
    temporary.replace(args.output)
    print(json.dumps({'checked': len(ids), 'statuses': dict(Counter(results[key]['check_status'] for key in ids)), 'output': str(args.output)}, ensure_ascii=False))

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    folder = Path(__file__).resolve().parent / 'data'
    parser.add_argument('--html-dir', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, default=folder / 'metadata.csv')
    parser.add_argument('--candidates', type=Path, default=folder / 'ung_vien_dan_su.csv')
    parser.add_argument('--output', type=Path, default=folder / 'document_number_audit.csv')
    parser.add_argument('--all-candidates', action='store_true', help='Include candidates without local HTML.')
    options = parser.parse_args()
    if not options.html_dir.is_dir():
        parser.error('--html-dir must be an existing directory')
    if options.output.resolve() in (options.metadata.resolve(), options.candidates.resolve()):
        parser.error('Output must not overwrite input CSV files')
    run(options)
