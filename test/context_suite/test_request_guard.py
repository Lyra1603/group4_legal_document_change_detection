from unittest import TestCase
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.request_guard import LocalRequestGuard


class RequestGuardTests(TestCase):
    def setUp(self):
        app = FastAPI()
        app.add_middleware(LocalRequestGuard, max_body_bytes=100)
        self.called = 0

        @app.api_route('/demo', methods=['GET', 'POST'])
        async def demo():
            self.called += 1
            return {'ok': True}

        self.app = app

    def test_supports_actual_loopback_and_in_process_client(self):
        with TestClient(self.app) as c:
            self.assertEqual(c.get('/demo').status_code, 200)
        with TestClient(self.app, base_url='http://127.0.0.1:8002', client=('127.0.0.1', 22222)) as c:
            self.assertEqual(c.post('/demo', headers={'Origin': 'http://127.0.0.1:8002'}).status_code, 200)
        self.assertEqual(self.called, 2)

    def test_nonlocal_peers_and_mismatched_browser_origin_do_not_dispatch(self):
        with TestClient(self.app, base_url='http://127.0.0.1:8002', client=('192.0.2.10', 22222)) as c:
            self.assertEqual(c.get('/demo').status_code, 403)
        with TestClient(self.app) as c:
            self.assertEqual(c.post('/demo', headers={'Origin': 'https://example.test'}).status_code, 403)
        self.assertEqual(self.called, 0)

    def test_applies_body_limit_before_dispatch(self):
        with TestClient(self.app) as c:
            r = c.post('/demo', headers={'Content-Length': '101'})
            self.assertEqual(r.status_code, 413)
            self.assertEqual(r.json()['detail']['code'], 'UPLOAD_TOO_LARGE')
        self.assertEqual(self.called, 0)
