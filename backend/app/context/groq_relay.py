"""Private, single-process rate control for the demo's Groq chat requests."""
from collections import deque
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import ceil
import random
import re
from threading import Lock, Thread
import time

import httpx

from .provider_settings import GROQ_URL

CHAT_PATH = "/v1/chat/completions"
_HEADER_NUMBERS = {
    "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens",
    "x-ratelimit-limit-requests", "x-ratelimit-remaining-requests",
}
_DURATIONS = {"h": 3600, "m": 60, "s": 1, "ms": 0.001}


def duration(value):
    value = value.strip()
    try:
        return max(0, min(float(value), 86400))
    except ValueError:
        parts = re.findall(r"(\d+(?:\.\d+)?)(ms|h|m|s)", value)
        if not parts or "".join(n + unit for n, unit in parts) != value:
            return 0
        return min(86400, sum(float(n) * _DURATIONS[unit] for n, unit in parts))


def integer(headers, name):
    value = headers.get(name, "")
    return int(value) if re.fullmatch(r"[0-9]{1,10}", value) else None


def completion_budget(payload, token_ceiling):
    messages = payload.get("messages")
    requested = payload.get("max_completion_tokens", payload.get("max_tokens", 1536))
    if (not isinstance(messages, list) or not messages or type(requested) is not int or requested < 1
            or payload.get("stream") or payload.get("n", 1) != 1
            or any(not isinstance(m, dict) or not isinstance(m.get("content"), str) for m in messages)):
        raise ValueError("GROQ_REQUEST_UNSUPPORTED")
    # Estimate from the actual UTF-8 prompt, including roles, formatting and chat framing.
    prompt = ceil(len(json.dumps(messages, ensure_ascii=False).encode("utf-8")) / 3) + 16 * len(messages)
    output = min(requested, token_ceiling - prompt)
    if output < min(512, requested):
        raise ValueError("GROQ_REQUEST_TOO_LARGE")
    return prompt + output, {**{k: v for k, v in payload.items() if k != "max_tokens"},
                             "max_completion_tokens": output}


class GroqBudget:
    def __init__(self, settings, journal, *, transport=None, clock=time.monotonic, sleep=time.sleep,
                 jitter=lambda: random.uniform(0.05, 0.20)):
        self.model = settings["GROQ_MODEL"].strip()
        self.key = settings["GROQ_API_KEY"].strip()
        limits = [int(settings.get(name, default)) for name, default in (
            ("GROQ_RPM", 12), ("GROQ_TPM", 6000), ("GROQ_RPD", 0), ("GROQ_TPD", 0))]
        self.rpm, self.tpm, self.rpd, self.tpd = limits
        if self.rpm < 1 or self.tpm < 256 or self.rpd < 0 or self.tpd < 0:
            raise ValueError("Invalid Groq rate configuration")
        self.journal = journal
        self.client = httpx.Client(transport=transport, trust_env=False, follow_redirects=False)
        self.clock, self.sleep, self.jitter = clock, sleep, jitter
        self.lock = Lock()
        self.minute, self.day = deque(), deque()
        self.tokens_left, self.tokens_reset = None, 0
        self.pause_until, self.daily_until = 0, 0

    def _record(self, session, **counts):
        if self.journal:
            try:
                with self.journal.open("a", encoding="utf-8") as output:
                    output.write(json.dumps({"session": session, "unix_time": round(time.time(), 3), **counts}) + "\n")
            except OSError:
                pass  # Diagnostics must not replace a confirmed provider response.

    def _delay(self, now, tokens):
        for window, seconds in [(self.minute, 60), (self.day, 86400)]:
            while window and window[0][0] + seconds <= now:
                window.popleft()
        delays = [self.pause_until - now, 0]
        if len(self.minute) >= self.rpm:
            delays.append(self.minute[0][0] + 60 - now)
        total = sum(cost for _, cost in self.minute)
        for when, cost in self.minute:
            if total + tokens <= self.tpm:
                break
            delays.append(when + 60 - now)
            total -= cost
        if self.tokens_left is not None and tokens > self.tokens_left:
            delays.append(self.tokens_reset - now)
        if ((self.rpd and len(self.day) >= self.rpd)
                or (self.tpd and sum(cost for _, cost in self.day) + tokens > self.tpd)
                or self.daily_until > now):
            return None
        return max(delays)

    def _observe(self, headers, now):
        actual_limit = integer(headers, "x-ratelimit-limit-tokens")
        if actual_limit:
            self.tpm = min(self.tpm, actual_limit)
        self.tokens_left = integer(headers, "x-ratelimit-remaining-tokens")
        self.tokens_reset = now + (duration(headers.get("x-ratelimit-reset-tokens", "")) or 60)
        if integer(headers, "x-ratelimit-remaining-requests") == 0:
            self.daily_until = now + (duration(headers.get("x-ratelimit-reset-requests", "")) or 86400)

    def request(self, payload, deadline, session):
        # One request in flight per model. All Docker workspaces share this budget.
        limit = min(deadline(), self.clock() + 90)
        if not self.lock.acquire(timeout=max(0, limit - self.clock())):
            return self._fail(session, "GROQ_BUDGET_TIMEOUT")
        try:
            if payload.get("model") != self.model:
                return self._fail(session, "GROQ_REQUEST_UNSUPPORTED")
            rate_error = 'GROQ_RATE_LIMIT_WAIT'
            for attempt in range(2):
                try:
                    cost, completion = completion_budget(payload, int(self.tpm * 0.90))
                except ValueError as exc:
                    return self._fail(session, str(exc))
                now = self.clock()
                wait = self._delay(now, cost)
                if wait is None:
                    return self._fail(session, "GROQ_DAILY_LIMIT")
                if now + wait + 1 >= min(limit, deadline()):
                    return self._fail(session, rate_error if wait else "GROQ_BUDGET_TIMEOUT")
                if wait:
                    self.sleep(wait)
                now = self.clock()
                if now + 1 >= min(limit, deadline()):
                    return self._fail(session, "GROQ_BUDGET_TIMEOUT")
                self.minute.append((now, cost))
                self.day.append((now, cost))
                try:
                    response = self.client.post(
                        GROQ_URL + "/chat/completions", json=completion,
                        headers={"Authorization": "Bearer " + self.key},
                        timeout=min(45, limit - now, deadline() - now),
                    )
                except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadError,
                        httpx.RemoteProtocolError) as exc:
                    # At most one retry total, shared with the 429 path. Keep
                    # charging both attempts: a reset may follow a sent request.
                    rate_error = "GROQ_UPSTREAM_UNAVAILABLE"
                    backoff = 1.0 + self.jitter()
                    self._record(session, code=rate_error, transport_error=type(exc).__name__, sent=True)
                    if attempt == 0 and self.clock() + backoff + 1 < min(limit, deadline()):
                        self.pause_until = max(self.pause_until, self.clock() + backoff)
                        continue
                    return self._fail(session, rate_error, sent=True)
                except httpx.TimeoutException:
                    return self._fail(session, "GROQ_UPSTREAM_TIMEOUT", sent=True)
                except httpx.RequestError:
                    return self._fail(session, "GROQ_UPSTREAM_UNAVAILABLE", sent=True)
                now = self.clock()
                self._observe(response.headers, now)
                record = {key: integer(response.headers, key) for key in sorted(_HEADER_NUMBERS)
                          if integer(response.headers, key) is not None}
                try:
                    body = response.json()
                except ValueError:
                    body = None
                usage = body.get("usage") if isinstance(body, dict) else None
                total = usage.get("total_tokens") if isinstance(usage, dict) else None
                actual = total if type(total) is int and total > 0 else None
                if actual is not None and response.status_code == 200:
                    # Replace the in-flight reservation with observed usage plus slack.
                    charged = ceil(actual * 1.10)
                    sent_at = self.minute[-1][0]
                    self.minute[-1] = self.day[-1] = (sent_at, charged)
                    record["actual_tokens"] = actual
                self._record(session, http_status=response.status_code, estimated_tokens=cost,
                             wait_seconds=round(wait, 3), **record)
                if response.status_code == 429:
                    rate_error = 'GROQ_UPSTREAM_RATE_LIMITED'
                    message = str(body.get("error", "") if isinstance(body, dict) else "")
                    daily = re.search(r"per day|\b[rt]pd\b|daily", message, re.I)
                    if daily or self.daily_until > now:
                        requests_reset = (duration(response.headers.get("x-ratelimit-reset-requests", ""))
                                          if integer(response.headers, "x-ratelimit-remaining-requests") == 0
                                          else 0)
                        delay = duration(response.headers.get("retry-after", "")) or requests_reset or 86400
                        self.daily_until = now + delay
                        return self._fail(session, "GROQ_DAILY_LIMIT")
                    # Respect Retry-After. With no such header use token reset or short backoff.
                    delay = (duration(response.headers.get("retry-after", ""))
                             or duration(response.headers.get("x-ratelimit-reset-tokens", ""))
                             or (2 ** attempt) + self.jitter())
                    self.pause_until = max(self.pause_until, now + delay)
                    if attempt == 0:
                        continue
                    return self._fail(session, rate_error)
                if response.status_code in {502, 503, 504} and attempt == 0:
                    rate_error = "GROQ_UPSTREAM_UNAVAILABLE"
                    backoff = duration(response.headers.get("retry-after", "")) or (1.0 + self.jitter())
                    if now + backoff + 1 < min(limit, deadline()):
                        self.pause_until = max(self.pause_until, now + backoff)
                        continue
                if response.status_code != 200 or not isinstance(body, dict):
                    code = ("GROQ_ACCESS_DENIED" if response.status_code in {401, 402, 403}
                            else "GROQ_UPSTREAM_UNAVAILABLE" if response.status_code >= 500
                            else "GROQ_REQUEST_REJECTED")
                    return self._fail(session, code)
                return 200, body
        finally:
            self.lock.release()

    def _fail(self, session, code, *, sent=False):
        self._record(session, code=code, sent=sent)
        # Terminal for this LightRAG request. Otherwise upstream tenacity would start
        # a second retry loop for our already exhausted 429/timeout budget.
        return 400, {"error": {"message": code, "code": code}}


class GroqRelay:
    def __init__(self, budget):
        self.budget = budget
        self.sessions = {}
        self.lock = Lock()
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.connection.settimeout(10)
                length = integer(self.headers, "Content-Length")
                if not length or length > 131072 or self.headers.get("Transfer-Encoding"):
                    self.send_error(413)
                    return
                try:
                    body = self.rfile.read(length)
                except OSError:
                    self.send_error(400)
                    return
                if len(body) != length:
                    self.send_error(400)
                    return
                # Finish consuming the bounded body before rejecting the request so
                # closing the socket cannot discard the error response on Windows.
                if self.path != CHAT_PATH:
                    self.send_error(404)
                    return
                authorization = self.headers.get("Authorization", "").encode("utf-8")
                with relay.lock:
                    binding = next((value for key, value in relay.sessions.items()
                                    if compare_digest(authorization, key)), None)
                if binding is None:
                    self.send_error(401)
                    return
                try:
                    payload = json.loads(body)
                    if not isinstance(payload, dict):
                        raise ValueError()
                except ValueError:
                    self.send_error(400)
                    return
                status, response = relay.budget.request(payload, *binding)
                data = json.dumps(response).encode("utf-8")
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

            def log_message(self, format, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True, name="pocs-groq-relay")
        self.thread.start()

    @property
    def docker_url(self):
        return f"http://host.docker.internal:{self.server.server_port}/v1"

    def register(self, token, deadline, session):
        with self.lock:
            self.sessions[("Bearer " + token).encode("utf-8")] = (deadline, session)

    def unregister(self, token):
        with self.lock:
            self.sessions.pop(("Bearer " + token).encode("utf-8"), None)

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        with self.budget.lock:
            self.budget.client.close()
