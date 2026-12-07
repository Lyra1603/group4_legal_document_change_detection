from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from tempfile import TemporaryDirectory
from threading import Thread
from time import sleep
import socket
from unittest.mock import patch
from hashlib import sha256
from backend.app.document_processing.target_lookup import Candidate
from test.demo_suite.test_web_demo import docx
import uvicorn
from playwright.sync_api import sync_playwright,expect
from backend.shared_demo import create_app,ROOT
from backend.app.context.shared_service import SharedContextService
from test.context_suite.test_shared_demo import DoubleOwnedServer,SETTINGS

for enabled in (False,True):
 with TemporaryDirectory() as temp:
  service=SharedContextService(ROOT,temp,SETTINGS,server_factory=DoubleOwnedServer) if enabled else SharedContextService(ROOT,temp,{})
  base=Path(temp)/'base.docx'
  source=Path(temp)/'amendment.docx'
  base.write_bytes(docx('Số: 01/2020/NĐ-CP','Điều 2. Thời hạn','Phải báo cáo trong 30 ngày.'))
  source.write_bytes(docx('Điều 1. Sửa đổi','Thay cụm từ “30 ngày” bằng “15 ngày” tại Điều 2 của văn bản số 01/2020/NĐ-CP.'))
  entry=Candidate('01/2020/NĐ-CP',base,sha256(base.read_bytes()).hexdigest(),'','','UI fixture','Historical version unverified')
  catalog_patch=patch('backend.shared_demo.load_catalog',return_value=[entry])
  catalog_patch.start()
  app=create_app(service=service,settings=SETTINGS if enabled else {})
  server=uvicorn.Server(uvicorn.Config(app,log_level='error'))
  listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen()
  port=listener.getsockname()[1]
  thread=Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True);thread.start()
  try:
   for _ in range(100):
    if server.started:break
    sleep(.1)
   with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='msedge',headless=True)
    page=browser.new_page()
    page.goto(f'http://127.0.0.1:{port}')
    page.locator('#s-file').set_input_files(str(source))
    page.get_by_role('button',name='Tìm văn bản gốc',exact=True).click()
    page.get_by_label('Bổ sung V1 cho 01/2020/NĐ-CP',exact=True).set_input_files(str(base))
    panel=page.locator('.target-context').first
    expect(panel).to_be_attached(timeout=120000)
    panel.locator('summary').first.click()
    if enabled:
     expect(panel.locator('blockquote').first).to_be_attached(timeout=20000)
     panel.locator('details summary').first.click()
     expect(panel.locator('blockquote').first).to_be_visible()
    else:
     expect(panel).to_contain_text('Chưa truy xuất được ngữ cảnh')
    page.get_by_role('button',name='Xem báo cáo đích này',exact=True).first.click()
    expect(page.locator('#report-items')).not_to_be_empty()
    print('WEB_PASS','retrieval_double' if enabled else 'retrieval_off',flush=True)
    page.screenshot(path=str(Path(temp)/'result.png'),full_page=True)
    browser.close()
  finally:
   server.should_exit=True;thread.join(timeout=10);listener.close();catalog_patch.stop()
