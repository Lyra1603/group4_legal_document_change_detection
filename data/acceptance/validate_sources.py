"""Validate acceptance source integrity, not application acceptance outcomes."""
import hashlib
import json
from pathlib import Path
from docx import Document

def validate(root):
    data=json.loads((root/'data/acceptance/cases.json').read_text(encoding='utf-8'))
    errors=[]; paragraphs={}
    for key,source in data['sources'].items():
        path=root/source['path']
        if not path.is_file():
            errors.append(f'{key}: missing source');continue
        if hashlib.sha256(path.read_bytes()).hexdigest()!=source['sha256']:
            errors.append(f'{key}: checksum mismatch')
        paragraphs[key]=[p.text for p in Document(str(path)).paragraphs]
    ids=set()
    for case in data['cases']:
        cid=case['id']
        if cid in ids:errors.append(f'{cid}: duplicate ID')
        ids.add(cid)
        for key in [case['s'],*case['available_v1'],*([case['upload_v1']] if case.get('upload_v1') else [])]:
            if key not in data['sources']:errors.append(f'{cid}: unknown source {key}')
        if not case['expected'] or not case['evidence']:errors.append(f'{cid}: missing expectations/evidence')
        for evidence in case['evidence']:
            key=evidence['source'];a=evidence['paragraph_start'];b=evidence['paragraph_end_exclusive']
            if key not in paragraphs or not 0<=a<b<=len(paragraphs[key]):
                errors.append(f'{cid}: invalid anchor {key}:{a}:{b}');continue
            if '\n'.join(paragraphs[key][a:b])!=evidence['text']:
                errors.append(f'{cid}: quote mismatch {key}:{a}:{b}')
    return data,errors

if __name__=='__main__':
    import sys
    sys.stdout.reconfigure(encoding='utf-8')
    data,errors=validate(Path(__file__).resolve().parents[2])
    if errors:
        print('\n'.join(errors));raise SystemExit(1)
    print(f"PASS source integrity: {len(data['cases'])} cases, {len(data['sources'])} sources. Application acceptance NOT evaluated.")
