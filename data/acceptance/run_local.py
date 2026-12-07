"""Capture real local API responses for the pinned acceptance sources.

Uses the local-rules comparison app and real target lookup endpoints. Catalog
loading is explicitly replaced with each case's allowed source inventory, not
with expected API responses. No browser or live provider comparison; shared comparison uses its real local fallback.
"""
import ipaddress
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from fastapi.testclient import TestClient
from backend.demo import app as local_app
from backend.shared_demo import create_app
from backend.app.document_processing.target_lookup import Candidate
from validate_sources import validate


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    suite,errors=validate(ROOT)
    if errors:raise SystemExit('\n'.join(errors))
    out=ROOT/'data/acceptance/evidence';out.mkdir(exist_ok=True)
    def source(key):return ROOT/suite['sources'][key]['path']
    def upload(key):return (source(key).name,source(key).read_bytes(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    def save(name,response):
        value={'http_status':response.status_code,'body':response.json()}
        (out/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        body=value['body']
        print(name,response.status_code,body.get('status',''),len(body.get('results',[])))
    attempts=[]
    original_connect=socket.socket.connect
    original_create=socket.create_connection
    def is_loopback(address):
        try:return ipaddress.ip_address(address[0]).is_loopback
        except (ValueError,TypeError,IndexError):return False
    def guarded_connect(sock,address):
        if is_loopback(address):return original_connect(sock,address)
        attempts.append('outbound connection blocked')
        raise RuntimeError('Acceptance run forbids external sockets')
    def guarded_create(address,*args,**kwargs):
        if is_loopback(address):return original_create(address,*args,**kwargs)
        attempts.append('outbound connection blocked')
        raise RuntimeError('Acceptance run forbids external sockets')
    # ASGI TestClient runs in-process; no listening port/provider is needed.
    with patch.object(socket.socket,'connect',guarded_connect),patch('socket.create_connection',guarded_create):
        with TestClient(local_app) as client:
            for name,v,s in [('pair09','V09','S09'),('pair10','V10','S10'),('wrong-v1','V09','S10')]:
                save(name,client.post('/api/compare',files={'doc_v1':upload(v),'doc_s':upload(s)}))
        numbers={'V09':'100/2006/NĐ-CP','V10':'05/2011/TT-BTP'}
        with TemporaryDirectory(prefix='pocs_acceptance_runtime_') as runtime:
            for name,keys in [('lookup-nine',['V09']),('lookup-one',['V10']),('lookup-empty',[]),('lookup-wrong',['V09'])]:
                inventory=[Candidate(numbers[k],source(k),hashlib.sha256(source(k).read_bytes()).hexdigest(),
                    '', '', 'acceptance-local-source','Historical version unverified') for k in keys]
                with patch('backend.shared_demo.load_catalog',return_value=inventory):
                    with TestClient(create_app(settings={},runtime=Path(runtime))) as client:
                        save(name,client.post('/api/demo/targets',files={'doc_s':upload('S09' if name=='lookup-nine' else 'S10')}))
                        if name in ('lookup-nine','lookup-one'):
                            save('shared-pair09' if name=='lookup-nine' else 'shared-pair10',client.post('/api/compare',files={'doc_v1':upload('V09' if name=='lookup-nine' else 'V10'),'doc_s':upload('S09' if name=='lookup-nine' else 'S10')}))
                        if name=='lookup-wrong':
                            save('verify-wrong-known',client.post('/api/demo/targets/verify-v1',files={'doc_v1':upload('V09')},data={'document_number':'05/2011/TT-BTP'}))
                            save('shared-wrong-v1',client.post('/api/compare',files={'doc_v1':upload('V09'),'doc_s':upload('S10')}))
                        if name=='lookup-one':
                            for key,label in [('V10','verify-correct'),('V09','verify-wrong')]:
                                save(label,client.post('/api/demo/targets/verify-v1',files={'doc_v1':upload(key)},data={'document_number':'05/2011/TT-BTP'}))
                            # Exercised route behavior only; browser continuity is not tested.
                            save('s-only-compare',client.post('/api/compare',files={'doc_s':upload('S10')}))
    metadata={'tested_sha':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
              'source_suite_baseline':suite['baseline_sha'],'python':sys.version,
              'application_worktree_diff_sha256':hashlib.sha256(subprocess.check_output(['git','diff','--','backend'],cwd=ROOT)).hexdigest(),
              'application_worktree_modified':bool(subprocess.check_output(['git','diff','--name-only','--','backend'],cwd=ROOT).strip()),
              'application_file_sha256':{name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in ['backend/app/document_processing/amendment_linker.py','backend/app/document_processing/atomic_amendments.py','backend/app/demo_runner.py','backend/app/document_processing/effect_extractor.py','frontend/src/pages/demo.js']},
              'network_attempts_blocked':attempts,'comparison_mode':'backend.demo and backend.shared_demo with empty provider settings; real local fallback',
              'lookup_mode':'backend.shared_demo; real endpoints with isolated source catalog',
              'harness_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'cases_sha256':hashlib.sha256((ROOT/'data/acceptance/cases.json').read_bytes()).hexdigest(),
              'limitations':['No live provider/LightRAG calls','No browser UI acceptance','Historical V1 legality pending independent review','Harness does not mutate application code']}
    (out/'run.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if attempts:raise SystemExit('Unexpected outbound attempt; inspect evidence')

if __name__=='__main__':main()
