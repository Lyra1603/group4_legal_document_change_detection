"""Rebuild a separately labelled DOCX from the pinned VBPL rendered snapshot.

Does not fetch web content or alter original corpus/raw files. Rebuilding may
change DOCX bytes; rerun provenance and acceptance validation before reuse.
"""
import hashlib,json,re
from pathlib import Path
from docx import Document

if __name__=='__main__':
    root=Path(__file__).resolve().parent
    source=root/'26170-rendered.json'
    manifest=json.loads((root/'26170-provenance.json').read_text(encoding='utf-8'))
    if hashlib.sha256(source.read_bytes()).hexdigest()!=manifest['snapshot_sha256']:
        raise SystemExit('Pinned source snapshot changed; review before conversion.')
    payload=json.loads(source.read_text(encoding='utf-8'));doc=Document()
    for line in payload['lines']:
        text=re.sub(r'【\d+†([^】]+)】',r'\1',line)
        text=re.sub(r'^#{1,6}\s+','',text).strip()
        if text:doc.add_paragraph(text)
    output=root/'05_2011_TT-BTP-rebuilt-review.docx'
    doc.save(str(output))
    print(output.name,hashlib.sha256(output.read_bytes()).hexdigest())
