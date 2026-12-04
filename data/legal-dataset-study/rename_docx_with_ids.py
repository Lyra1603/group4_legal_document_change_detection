"""Rename corpus DOCX to <document-number>-<dataset-id>.docx without editing content.

Default: validate/preview. --apply also updates candidate paths and writes a map.
"""
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import sys
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[2]
STUDY = Path('data/legal-dataset-study/data')
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from backend.app.document_processing.document_number import dataset_docx_filename
# Header/title checks below disambiguate these legacy files, not their legal effect.
LEGACY = {
    '01_2002_CT-UB.docx': ('71613', 'LẠNG SƠN'),
    '05_2011_CT-UBND.docx': ('89345', 'QUẬN 4'),
    '13_2021_TT-BTP.docx': ('152408', '13/2021/TT-BTP'),
    '35_2001_CT-UB.docx': ('20283', 'HÀ NỘI'),
}

def native_path(path):
    # Extended-length Win32 paths retain the full legal number and dataset ID.
    path = Path(path)
    return Path('\\\\?\\' + str(path.resolve())) if os.name == 'nt' else path

def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)

def csv_bytes(columns, rows):
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, fieldnames=columns, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode('utf-8-sig')

def migrate(root, apply=False):
    root = Path(root).resolve()
    folder = root / STUDY
    corpus = folder / 'lightrag'
    catalog = folder / 'ung_vien_dan_su.csv'
    mapping = folder / 'docx_filename_migration.csv'
    before = catalog.read_bytes()
    columns, rows = read_csv(catalog)
    by_id = {r['id']: r for r in rows}
    if len(by_id) != len(rows):
        raise ValueError('Duplicate candidate IDs')
    metadata = folder / 'metadata.csv'
    metadata_hash = hashlib.sha256(metadata.read_bytes()).hexdigest()
    with metadata.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        source_columns = reader.fieldnames
        matched = set()
        for r in reader:
            if r['id'] in by_id:
                if any(by_id[r['id']][c] != r[c] for c in source_columns):
                    raise ValueError('Candidate/source metadata mismatch: ' + r['id'])
                matched.add(r['id'])
    if matched != by_id.keys():
        raise ValueError('Candidate ID absent from metadata')
    by_path = {}
    for r in rows:
        if r['download_status'] == 'success':
            by_path.setdefault(r['download_path'], []).append(r)
    prior = {p['new_path']:p for p in read_csv(mapping)[1]} if mapping.exists() else {}
    plan = []
    for source in sorted(corpus.rglob('*.docx')):
        if not source.resolve().is_relative_to(corpus.resolve()):
            raise ValueError('Corpus path escapes the intended directory')
        old = source.relative_to(root).as_posix()
        owners = by_path.get(old, [])
        basis = 'existing_success_catalog_mapping'
        if not owners and old in prior:
            entry = prior[old]
            row = by_id[entry['id']]
            if row['download_path'] != old or hashlib.sha256(native_path(source).read_bytes()).hexdigest() != entry['sha256']:
                raise ValueError('Previous migration mapping no longer matches the file')
            owners = [row]
            basis = entry['identity_basis']
        if not owners and source.name in LEGACY:
            identity, marker = LEGACY[source.name]
            row = by_id[identity]
            if row['download_path'] != old:
                raise ValueError('Legacy mapping differs from the reviewed catalog')
            with zipfile.ZipFile(source) as archive:
                tree = ET.fromstring(archive.read('word/document.xml'))
            text = ' '.join(' '.join(n.itertext()) for n in tree.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t'))
            if marker.casefold() not in ' '.join(text.split()).casefold():
                raise ValueError('Legacy header/title check failed: ' + identity)
            owners = [row]
            basis = 'legacy_catalog_and_docx_header_or_title_check'
        if len(owners) != 1:
            raise ValueError('Cannot determine a unique ID for ' + old)
        row = owners[0]
        if not row['id'] or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in row['id']):
            raise ValueError('Unsafe dataset ID')
        target = source.with_name(dataset_docx_filename(row['so_ky_hieu'], row['id']))
        if target != source and native_path(target).exists():
            raise FileExistsError(target)
        plan.append(dict(id=row['id'], old_path=old, new_path=target.relative_to(root).as_posix(),
                         sha256=hashlib.sha256(native_path(source).read_bytes()).hexdigest(), identity_basis=basis,
                         download_status=row['download_status']))
    if len({p['new_path'].casefold() for p in plan}) != len(plan):
        raise ValueError('Duplicate output paths')
    changed = [p for p in plan if p['old_path'] != p['new_path']]
    if not changed:
        return dict(renamed=0, files=len(plan), dry_run=not apply)
    if mapping.exists():
        raise FileExistsError('Migration map already exists; review before replacing it')
    plan_by_old = {p['old_path']:p for p in plan}
    for r in rows:
        old = r['download_path']
        if old in plan_by_old:
            entry = plan_by_old[old]
            if r['id'] == entry['id']:
                r['download_path'] = entry['new_path']
            else:
                # A previous filename collision does not bind this ID to the owner's file.
                path = Path(old)
                r['download_path'] = path.with_name(dataset_docx_filename(r['so_ky_hieu'], r['id'])).as_posix()
    result = dict(files=len(plan), renamed=len(changed), dry_run=not apply,
                  legacy_files=sum(p['identity_basis'].startswith('legacy') for p in plan))
    if not apply:
        return result
    backup = Path(tempfile.mkdtemp(prefix='pocs-id-filenames-backup-'))
    (backup / 'ung_vien_dan_su.csv').write_bytes(before)
    map_bytes = csv_bytes(list(plan[0]), plan)
    (backup / 'docx_filename_migration.csv').write_bytes(map_bytes)
    moved = []
    written = None
    try:
        for p in changed:
            source, target = root / p['old_path'], root / p['new_path']
            native_path(source).rename(native_path(target))
            moved.append(p)
        for p in plan:
            if hashlib.sha256(native_path(root / p['new_path']).read_bytes()).hexdigest() != p['sha256']:
                raise RuntimeError('DOCX content changed: ' + p['id'])
        if catalog.read_bytes() != before:
            raise RuntimeError('Candidate CSV changed concurrently')
        written = csv_bytes(columns, rows)
        staged_catalog = catalog.with_suffix('.csv.tmp')
        staged_catalog.write_bytes(written)
        staged_catalog.replace(catalog)
        staged_map = mapping.with_suffix('.csv.tmp')
        staged_map.write_bytes(map_bytes)
        staged_map.replace(mapping)
        if hashlib.sha256(metadata.read_bytes()).hexdigest() != metadata_hash:
            raise RuntimeError('Metadata changed during migration')
    except BaseException:
        for p in reversed(moved):
            target, source = root / p['new_path'], root / p['old_path']
            if native_path(target).exists() and not native_path(source).exists():
                native_path(target).rename(native_path(source))
        if written is not None and catalog.read_bytes() == written:
            catalog.write_bytes(before)
        raise
    return {**result, 'backup':str(backup), 'mapping':mapping.relative_to(root).as_posix()}

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    print(json.dumps(migrate(ROOT, args.apply), ensure_ascii=True, indent=2))
