"""Use HTTP doubles for pacing, budget outcomes and relay route restrictions."""
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

import httpx

from backend.app.context.groq_relay import GroqBudget, GroqRelay, duration


MODEL = "openai/gpt-oss-20b"
SETTINGS = {"GROQ_MODEL": MODEL, "GROQ_API_KEY": "upstream-demo-test-key"}
PAYLOAD = {"model": MODEL, "messages": [{"role": "user", "content": "Nội dung thử"}],
           "max_tokens": 128}


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.now = 0.0
        self.waits = []
        self.calls = []
        self.queue = []
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.journal = Path(temp.name) / "requests.jsonl"

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds

    def make_budget(self, **limits):
        def reply(request):
            self.calls.append((self.now, request))
            event = self.queue.pop(0)
            if isinstance(event, httpx.RequestError):
                raise event
            return event

        budget = GroqBudget({**SETTINGS, **limits}, self.journal,
                            transport=httpx.MockTransport(reply),
                            clock=lambda: self.now, sleep=self.sleep, jitter=lambda: 0.1)
        self.addCleanup(budget.client.close)
        return budget

    def test_bounds_output_and_tracks_usage_without_prompt_or_key(self):
        budget = self.make_budget(GROQ_TPM="1000")
        self.queue.append(httpx.Response(200, json={"usage": {"total_tokens": 100}}))
        self.assertEqual(budget.request({**PAYLOAD, "max_tokens": 1500}, lambda: 240, "A")[0], 200)
        _, request = self.calls[0]
        self.assertEqual(str(request.url), "https://api.groq.com/openai/v1/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer " + SETTINGS["GROQ_API_KEY"])
        outbound = json.loads(request.content)
        self.assertNotIn("max_tokens", outbound)
        self.assertLess(outbound["max_completion_tokens"], 900)
        self.assertIn('"actual_tokens": 100', self.journal.read_text(encoding="utf-8"))
        self.assertNotIn(SETTINGS["GROQ_API_KEY"], self.journal.read_text(encoding="utf-8"))
        self.assertNotIn("Nội dung thử", self.journal.read_text(encoding="utf-8"))
        oversize = {**PAYLOAD, "messages": [{"role": "user", "content": "x" * 3000}]}
        error = budget.request(oversize, lambda: 240, "A")[1]["error"]["code"]
        self.assertEqual(error,"GROQ_REQUEST_TOO_LARGE")
        self.assertEqual(len(self.calls),1)

    def test_shared_rpm_and_observed_tpm_rate_limits(self):
        budget = self.make_budget(GROQ_RPM="2", GROQ_TPM="6000")
        self.queue.extend([httpx.Response(200, headers={"x-ratelimit-limit-tokens": "2200",
                           "x-ratelimit-remaining-tokens": "50", "x-ratelimit-reset-tokens": "5.5s"},
                           json={}), httpx.Response(200, json={}), httpx.Response(200, json={})])
        for session in ("A", "B", "C"):
            self.assertEqual(budget.request(PAYLOAD, lambda: 240, session)[0], 200)
        self.assertEqual(budget.tpm, 2200)
        self.assertEqual([when for when,_ in self.calls], [0, 5.5, 60])
        self.assertEqual(duration("1m2.5s"), 62.5)

    def test_429_wait_is_bounded_and_retry_after_takes_precedence(self):
        budget = self.make_budget()
        self.queue.extend([httpx.Response(429, headers={"retry-after": "7",
            "x-ratelimit-reset-tokens": "1s"}, json={}), httpx.Response(200, json={}),
            httpx.Response(429, headers={"retry-after": "50"}, json={})])
        self.assertEqual(budget.request(PAYLOAD, lambda: 240, "A")[0], 200)
        self.assertEqual(self.waits, [7])
        error = budget.request(PAYLOAD, lambda: 20, "B")[1]["error"]["code"]
        self.assertEqual(error, "GROQ_UPSTREAM_RATE_LIMITED")
        self.assertEqual(len(self.calls), 3)

    def test_preflight_wait_aborts_locally_without_an_upstream_429(self):
        budget = self.make_budget(GROQ_RPM="1")
        self.queue.append(httpx.Response(200, json={}))
        self.assertEqual(budget.request(PAYLOAD, lambda: 240, "A")[0], 200)
        error = budget.request(PAYLOAD, lambda: 20, "B")[1]["error"]["code"]
        self.assertEqual(error, "GROQ_RATE_LIMIT_WAIT")
        self.assertEqual(len(self.calls), 1)

    def test_daily_stop_prevents_more_provider_calls(self):
        budget = self.make_budget()
        self.queue.append(httpx.Response(429, headers={"x-ratelimit-remaining-requests": "0",
                          "x-ratelimit-reset-requests": "3h"}, json={}))
        for session in ("A", "B"):
            error = budget.request(PAYLOAD, lambda: 240, session)[1]["error"]["code"]
            self.assertEqual(error, "GROQ_DAILY_LIMIT")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.waits, [])

    def test_daily_token_limit_uses_retry_after_instead_of_request_reset(self):
        budget = self.make_budget()
        headers = {"retry-after": "200", "x-ratelimit-remaining-requests": "25",
                   "x-ratelimit-reset-requests": "5s"}
        self.queue.append(httpx.Response(429, headers=headers, json={"error": {"message": "Tokens per day"}}))
        error = budget.request(PAYLOAD, lambda: 240, "A")[1]["error"]["code"]
        self.assertEqual(error, "GROQ_DAILY_LIMIT")
        self.assertEqual(budget.daily_until, 200)
        self.assertEqual(len(self.calls), 1)

    def test_network_reset_retries_once_and_counts_both_attempts(self):
        budget = self.make_budget()
        self.queue.extend([httpx.ReadError("synthetic reset"), httpx.Response(200, json={})])
        self.assertEqual(budget.request(PAYLOAD, lambda: 30, "A")[0], 200)
        self.assertEqual(self.waits, [1.1])
        self.assertEqual(len(budget.minute), 2)
        self.assertIn('"transport_error": "ReadError"', self.journal.read_text(encoding="utf-8"))

    def test_network_retry_obeys_deadline(self):
        budget = self.make_budget()
        self.queue.append(httpx.ConnectError("synthetic connect failure"))
        status, result = budget.request(PAYLOAD, lambda: 2, "A")
        self.assertEqual(status, 400)
        self.assertEqual(result["error"]["code"], "GROQ_UPSTREAM_UNAVAILABLE")
        self.assertEqual(len(self.calls), 1)

    def test_gateway_then_rate_limit_share_one_retry(self):
        budget = self.make_budget()
        self.queue.extend([httpx.Response(503, json={}, headers={"retry-after": "2"}),
                           httpx.Response(429, json={})])
        status, result = budget.request(PAYLOAD, lambda: 30, "A")
        self.assertEqual(status, 400)
        self.assertEqual(result["error"]["code"], "GROQ_UPSTREAM_RATE_LIMITED")
        self.assertEqual(self.waits, [2])
        self.assertEqual(len(self.calls), 2)

    def test_timeout_is_terminal_for_this_request(self):
        def broken(request):
            raise httpx.ReadTimeout("synthetic", request=request)
        with httpx.Client(transport=httpx.MockTransport(broken)) as client:
            budget = self.make_budget()
            budget.client.close()
            budget.client = client
            error = budget.request(PAYLOAD, lambda: 240, "A")[1]["error"]["code"]
            self.assertEqual(error, "GROQ_UPSTREAM_TIMEOUT")
            self.assertIn('"sent": true', self.journal.read_text(encoding="utf-8"))

    def test_http_route_needs_session_token_and_rejects_other_paths(self):
        budget = self.make_budget()
        self.queue.append(httpx.Response(200, json={}))
        relay = GroqRelay(budget)
        self.addCleanup(relay.close)
        relay.register("temporary-token", lambda: 240, "A")
        url = f"http://127.0.0.1:{relay.server.server_port}/v1"
        with httpx.Client(trust_env=False) as client:
            auth = {"Authorization": "Bearer temporary-token"}
            self.assertEqual(client.post(url + "/chat/completions", json=PAYLOAD).status_code, 401)
            self.assertEqual(client.post(url + "/models", headers=auth, json=PAYLOAD).status_code, 404)
            self.assertEqual(client.post(url + "/chat/completions", headers=auth, json=PAYLOAD).status_code, 200)
            relay.unregister("temporary-token")
            self.assertEqual(client.post(url + "/chat/completions", headers=auth, json=PAYLOAD).status_code, 401)
        self.assertEqual(len(self.calls),1)
