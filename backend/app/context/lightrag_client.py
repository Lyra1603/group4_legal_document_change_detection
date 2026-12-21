"""Narrow HTTP adapter for HKUDS/LightRAG v1.5.7 (28ff1b05...).

Comparison calls use one bounded ingestion. The explicit corpus CLI may submit
multiple batches to one persistent dedicated workspace and resume from its
endpoint ledger. Each endpoint remains reserved to one owner; no global delete
or dynamic workspace switching is used.
"""
from __future__ import annotations

from email.utils import parsedate_to_datetime
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import time
from threading import Lock
from urllib.parse import quote, urlsplit

import httpx

from ..analysis_progress import notify
from ..config import LightRAGConfig
from .chunk_builder import SourceChunk

UPSTREAM_COMMIT = "28ff1b05f2ac3f3e6fa14dd2cd33656579bd0c9c"
UPSTREAM_VERSION = "1.5.7"


MAX_QUERY_CHARS = 8000


class RetrievalError(RuntimeError):
    """Safe code only; response bodies/credentials must not enter logs/errors."""
    def __init__(self, code: str, *, retry_after=None, detail=None):
        self.code = code
        self.retry_after = retry_after
        self.detail = detail
        super().__init__(code)


_GROQ_FAILURES = {
    'GROQ_REQUEST_TOO_LARGE': 'INPUT_TOO_LARGE',
    'GROQ_DAILY_LIMIT': 'DAILY_LIMIT',
    'GROQ_UPSTREAM_TIMEOUT': 'TIMEOUT',
    'GROQ_BUDGET_TIMEOUT': 'TIMEOUT',
    'GROQ_RATE_LIMIT_WAIT': 'RATE_LIMIT_WAIT',
    'GROQ_UPSTREAM_RATE_LIMITED': 'RATE_LIMITED',
    'GROQ_ACCESS_DENIED': 'ACCESS_DENIED',
    'GROQ_UPSTREAM_UNAVAILABLE': 'UNAVAILABLE',
}


def _groq_failure(message):
    return next((code for marker, code in _GROQ_FAILURES.items() if marker in message), None)


def _index_failure_code(docs):
    # Return only known codes. Provider messages can contain input or secrets.
    errors = [str(doc.get('error_msg') or '') for doc in docs if doc.get('status') == 'failed']
    for message in errors:
        if code := _groq_failure(message):
            return 'INDEX_PROVIDER_' + code
    rules = (
        ('INDEX_OUTPUT_TRUNCATED', r'EmptyTruncatedResponseError|empty.+truncat'),
        ('INDEX_PROVIDER_RATE_LIMITED', r'\b(?:429|RateLimitError|RESOURCE_EXHAUSTED|RATE_TOKEN_LIMIT_EXCEEDED|RATE_REQUEST_LIMIT_EXCEEDED)\b'),
        ('INDEX_PROVIDER_ACCESS_DENIED', r'\b(?:401|402|403|AUTHZ_INSUFFICIENT_BALANCE|AUTH_INVALID_API_KEY)\b'),
        ('INDEX_PROVIDER_UNAVAILABLE', r'\b(?:502|503|504|SERVICE_UNAVAILABLE)\b'),
    )
    for code, pattern in rules:
        if any(re.search(pattern, message, re.IGNORECASE) for message in errors):
            return code
    return 'INDEX_FAILED'


def _index_failure(docs):
    code = _index_failure_code(docs)
    waits = []
    if code == 'INDEX_PROVIDER_RATE_LIMITED':
        for doc in docs:
            match = re.search(r'try again in (\d+(?:\.\d+)?)(ms|s)\b', str(doc.get('error_msg') or ''), re.I)
            if match:
                seconds = float(match[1]) / (1000 if match[2].lower() == 'ms' else 1)
                waits.append(min(86400, int(seconds + 0.999)))
    return RetrievalError(code, retry_after=max(waits) if waits else None)


def lock_file(lock_path):
    stream = lock_path.open("a+b")
    try:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, ImportError):
        stream.close()
        raise RetrievalError("SERVER_RESERVED") from None
    return stream


def unlock_file(stream):
    if stream is None:
        return
    try:
        stream.seek(0)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
    finally:
        stream.close()


class LightRAGClient:
    def __init__(self, config: LightRAGConfig, comparison_id: str, ledger_dir: Path,
                 *, deadline: float, transport=None, resume: bool = False):
        if not comparison_id:
            raise ValueError("comparison_id required")
        self.config, self.deadline = config, deadline
        self.comparison_id = comparison_id
        self.ready = False
        self.registry_sources: set[str] = set()
        self.ids: dict[str, str] = {}
        self.track_id: str | None = None
        self.tracks: list[dict] = []
        self.submitted = False
        self._index_lock = Lock()
        self.closed = False
        # Normalize default ports/trailing slash to avoid trivial alias races.
        url = urlsplit(config.base_url)
        port = url.port or (443 if url.scheme == "https" else 80)
        endpoint = f"{url.scheme}://{url.hostname.lower()}:{port}{url.path.rstrip('/')}"
        ledger_dir.mkdir(parents=True, exist_ok=True)
        self.ledger = ledger_dir / (hashlib.sha256(endpoint.encode()).hexdigest() + ".json")
        self.state = {"comparison_id": comparison_id, "endpoint_hash": self.ledger.stem,
                      "workspace": config.workspace, "upstream_commit": UPSTREAM_COMMIT,
                      "phase": "RESERVED", "track_id": None, "tracks": [],
                      "sources": [], "documents": {}}
        self._lock_stream = None
        self._lock_stream = lock_file(self.ledger.with_suffix(".json.lock"))
        self.http = None
        try:
            if resume:
                try:
                    state = json.loads(self.ledger.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    raise RetrievalError("RESUME_LEDGER_INVALID") from None
                if not isinstance(state, dict):
                    raise RetrievalError("RESUME_LEDGER_INVALID")
                self.state = state
                if (state.get("comparison_id") != comparison_id
                        or state.get("endpoint_hash") != self.ledger.stem
                        or state.get("workspace") != config.workspace
                        or state.get("upstream_commit") != UPSTREAM_COMMIT):
                    raise RetrievalError("RESUME_SCOPE_MISMATCH")
                if state.get("phase") == "SUBMITTING_UNKNOWN_UNTIL_ACK":
                    raise RetrievalError("INDEX_SUBMISSION_UNCERTAIN")
                try:
                    self.tracks = state["tracks"]
                    self.registry_sources = set(state["sources"])
                    self.ids = dict(state["documents"])
                    self.track_id = state["track_id"]
                    if not isinstance(self.tracks, list) or any(not isinstance(t, dict) for t in self.tracks):
                        raise TypeError
                except (KeyError, TypeError, ValueError):
                    raise RetrievalError("RESUME_LEDGER_INVALID") from None
                self.submitted = bool(self.tracks)
            else:
                if self.ledger.exists():
                    raise RetrievalError("SERVER_RESERVED")
                self._save("RESERVED")
            self.http = httpx.Client(base_url=config.base_url.rstrip("/"), transport=transport,
                                     headers={"X-API-Key": config.api_key} if config.api_key else {},
                                     follow_redirects=False, trust_env=False)
            if resume and self.tracks:
                self.verify_identity()
                self._resume_tracks()
        except BaseException:
            self.close()
            raise

    def _save(self, phase: str):
        self.state.update(phase=phase, track_id=self.track_id, tracks=self.tracks,
                          sources=sorted(self.registry_sources), documents=self.ids)
        # The reservation itself must remain present on crash; no automatic unlock.
        temporary = self.ledger.with_suffix(self.ledger.suffix + ".tmp")
        with temporary.open("w", encoding="utf-8", newline="\n") as f:
            json.dump(self.state, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, self.ledger)

    def _request(self, method: str, path: str, *, deadline=None, **kwargs):
        end = self.deadline if deadline is None else deadline
        # Query is read-only at the application boundary. Never replay ingestion
        # or deletion after an uncertain acknowledgement.
        retryable = method == "GET" or (method == "POST" and path == "/query/data")
        for attempt in range(2 if retryable else 1):
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise RetrievalError("RETRIEVAL_TIMEOUT")
            try:
                with self.http.stream(method, path, timeout=min(self.config.timeout, remaining), **kwargs) as r:
                    if r.status_code == 429:
                        hint = r.headers.get("Retry-After", "")
                        delay = int(hint) if re.fullmatch(r"[0-9]{1,6}", hint) else None
                        if hint and delay is None:
                            try:
                                delay = max(0, int(parsedate_to_datetime(hint).timestamp() - time.time() + 0.999))
                            except (ValueError, TypeError, OverflowError, OSError):
                                pass
                        indexing = method == "POST" and path == "/documents/texts"
                        if (not indexing and retryable and attempt == 0 and delay is not None
                                and time.monotonic() + delay < end):
                            time.sleep(delay)
                            continue
                        code = "INDEX_PROVIDER_RATE_LIMITED" if indexing else "RETRIEVAL_PROVIDER_RATE_LIMITED"
                        raise RetrievalError(code, retry_after=delay)
                    if r.status_code >= 300:
                        if path == "/query/data":
                            first = next(r.iter_bytes(chunk_size=4096), b"")
                            if code := _groq_failure(first.decode("utf-8", errors="replace")):
                                raise RetrievalError("RETRIEVAL_PROVIDER_" + code)
                        if r.status_code in {500, 502, 503, 504} and retryable and attempt == 0:
                            time.sleep(min(1.0, max(0.0, end - time.monotonic())))
                            continue
                        raise RetrievalError("RETRIEVAL_HTTP_ERROR")
                    data = bytearray()
                    for part in r.iter_bytes():
                        if time.monotonic() >= end:
                            raise RetrievalError("RETRIEVAL_TIMEOUT")
                        data.extend(part)
                        if len(data) > self.config.max_response_bytes:
                            raise RetrievalError("RETRIEVAL_RESPONSE_LIMIT")
                result = json.loads(data)
                if not isinstance(result, dict):
                    raise RetrievalError("RETRIEVAL_PROTOCOL_ERROR")
                return result
            except httpx.TimeoutException:
                if retryable and attempt == 0:
                    continue
                raise RetrievalError("RETRIEVAL_TIMEOUT") from None
            except httpx.RequestError:
                if retryable and attempt == 0:
                    continue
                raise RetrievalError("RETRIEVAL_UNAVAILABLE") from None
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise RetrievalError("RETRIEVAL_PROTOCOL_ERROR") from None
        raise RetrievalError("RETRIEVAL_UNAVAILABLE")

    def verify_identity(self):
        health = self._request("GET", "/health")
        if health.get("status") != "healthy" or health.get("core_version") != UPSTREAM_VERSION:
            raise RetrievalError("SERVER_VERSION_UNVERIFIED")
        if health.get("configuration", {}).get("workspace") != self.config.workspace:
            raise RetrievalError("SERVER_SCOPE_UNVERIFIED")
        return health

    def verify_server(self):
        health = self.verify_identity()
        if health.get("pipeline_busy") or health.get("pipeline_active"):
            raise RetrievalError("SERVER_NOT_EMPTY")
        counts = self._request("GET", "/documents/status_counts").get("status_counts")
        if not isinstance(counts, dict) or not counts or any(type(v) is not int or v != 0 for v in counts.values()):
            raise RetrievalError("SERVER_NOT_EMPTY")
        self._save("VERIFIED_EMPTY")

    def _track(self, track_id=None, allowed_sources=None, *, deadline=None):
        track_id = self.track_id if track_id is None else track_id
        if not track_id:
            raise RetrievalError("INDEX_TRACKING_UNKNOWN")
        data = self._request("GET", "/documents/track_status/" + quote(track_id, safe=""), deadline=deadline)
        docs = data.get("documents")
        if data.get("track_id") != track_id or not isinstance(docs, list):
            raise RetrievalError("INDEX_PROTOCOL_ERROR")
        seen_sources, seen_ids = set(), set()
        expected_sources = self.registry_sources if allowed_sources is None else set(allowed_sources)
        for doc in docs:
            if not isinstance(doc, dict):
                raise RetrievalError("INDEX_PROTOCOL_ERROR")
            source, did = doc.get("file_path"), doc.get("id")
            if not isinstance(source, str) or source not in expected_sources or not isinstance(did, str) or not did or source in seen_sources or did in seen_ids:
                raise RetrievalError("INDEX_SOURCE_MISMATCH")
            if source in self.ids and self.ids[source] != did:
                raise RetrievalError("INDEX_SOURCE_MISMATCH")
            if did in self.ids.values() and self.ids.get(source) != did:
                raise RetrievalError("INDEX_SOURCE_MISMATCH")
            seen_sources.add(source)
            seen_ids.add(did)
            self.ids[source] = did
        return docs

    def index(self, chunks: list[SourceChunk]):
        with self._index_lock:
            sources = {c.file_source for c in chunks}
            if self.submitted and sources != self.registry_sources:
                raise RetrievalError("INDEX_ALREADY_SUBMITTED")
            return self._index_batch(chunks)

    def index_batch(self, chunks: list[SourceChunk]):
        """Index one bounded batch in a persistent corpus workspace.

        The caller must persist the returned source mapping. Repeating an
        acknowledged batch is idempotent; an unknown POST acknowledgement is
        deliberately quarantined instead of replayed.
        """
        with self._index_lock:
            return self._index_batch(chunks)

    def _index_batch(self, chunks: list[SourceChunk]):
        sources = {c.file_source for c in chunks}
        oversized = sum(len(c.text) > self.config.max_chunk_chars for c in chunks)
        foreign = sum(c.comparison_id != self.comparison_id for c in chunks)
        if not chunks or len(sources) != len(chunks) or len(chunks) > self.config.max_chunks or oversized or foreign:
            raise RetrievalError("INDEX_INPUT_INVALID", detail=(
                f"Số đoạn {len(chunks)}/{self.config.max_chunks}, vượt độ dài {oversized}, "
                f"trùng nguồn {len(chunks) - len(sources)}, sai lượt đối chiếu {foreign}."
            ))
        if self.state.get("phase") == "SUBMITTING_UNKNOWN_UNTIL_ACK":
            raise RetrievalError("INDEX_SUBMISSION_UNCERTAIN")
        prior = next((track for track in self.tracks if set(track.get("sources", [])) == sources), None)
        if prior:
            track_id = prior.get("track_id")
            if not isinstance(track_id, str) or not track_id:
                raise RetrievalError("INDEX_TRACKING_UNKNOWN")
            while True:
                docs = self._track(track_id, sources)
                if any(d.get("status") == "failed" for d in docs):
                    prior["phase"] = "FAILED"
                    self.track_id = track_id
                    self._save("BATCH_FAILED")
                    raise _index_failure(docs)
                if len(docs) == len(chunks) and all(d.get("status") == "processed" for d in docs):
                    prior["phase"] = "READY"
                    self.track_id = track_id
                    phases = {t.get("phase") for t in self.tracks}
                    self.ready = "READY" in phases and phases <= {"READY", "FAILED"}
                    self._save("READY" if self.ready else "BATCH_READY")
                    return
                self.track_id = track_id
                self._pause(self.deadline, code="INDEX_TIMEOUT")
        if sources & self.registry_sources:
            raise RetrievalError("INDEX_SOURCE_DUPLICATE")
        if not self.submitted:
            self.verify_server()
        self.state["pending_sources"] = sorted(sources)
        self._save("SUBMITTING_UNKNOWN_UNTIL_ACK")
        response = self._request("POST", "/documents/texts", json={
            "texts": [c.indexed_text for c in chunks],
            "file_sources": [c.file_source for c in chunks]})
        track_id = response.get("track_id") or None
        if response.get("status") != "success" or not isinstance(track_id, str):
            self._save("SUBMITTING_UNKNOWN_UNTIL_ACK")
            raise RetrievalError("INDEX_SUBMISSION_UNCERTAIN")
        self.state.pop("pending_sources", None)
        self.track_id = track_id
        self.submitted = True
        track = {"track_id": track_id, "sources": sorted(sources), "phase": "SUBMITTED"}
        self.tracks.append(track)
        self.registry_sources.update(sources)
        self._save("SUBMITTED")
        while True:
            docs = self._track(track_id, sources)
            notify("INDEX", batch_done=sum(d.get("status") == "processed" for d in docs))
            if any(d.get("status") == "failed" for d in docs):
                track["phase"] = "FAILED"
                self._save("BATCH_FAILED")
                raise _index_failure(docs)
            if len(docs) == len(chunks) and all(d.get("status") == "processed" for d in docs):
                track["phase"] = "READY"
                phases = {t.get("phase") for t in self.tracks}
                self.ready = "READY" in phases and phases <= {"READY", "FAILED"}
                self._save("READY" if self.ready else "BATCH_READY")
                return
            self._pause(self.deadline, code="INDEX_TIMEOUT")

    def _resume_tracks(self):
        for track in self.tracks:
            track_id = track.get("track_id")
            sources = set(track.get("sources", []))
            if not isinstance(track_id, str) or not track_id or not sources or not sources <= self.registry_sources:
                raise RetrievalError("RESUME_LEDGER_INVALID")
            while True:
                docs = self._track(track_id, sources)
                if any(d.get("status") == "failed" for d in docs):
                    track["phase"] = "FAILED"
                    self.track_id = track_id
                    self._save("BATCH_FAILED")
                    break
                if len(docs) == len(sources) and all(d.get("status") == "processed" for d in docs):
                    track["phase"] = "READY"
                    self.track_id = track_id
                    break
                self.track_id = track_id
                self._pause(self.deadline, code="INDEX_TIMEOUT")
        phases = {t.get("phase") for t in self.tracks}
        self.ready = bool(self.tracks) and "READY" in phases and phases <= {"READY", "FAILED"}
        self.submitted = bool(self.tracks)
        self._save("READY" if self.ready else "RESUMED")

    def _pause(self, deadline, *, code="INDEX_NOT_READY"):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RetrievalError(code)
        time.sleep(min(self.config.poll_interval, remaining))

    def query(self, query: str):
        if not self.ready:
            raise RetrievalError("INDEX_NOT_READY")
        if not query.strip() or len(query) > MAX_QUERY_CHARS:
            raise RetrievalError("QUERY_INVALID")
        result = self._request("POST", "/query/data", json={
            "query": query, "mode": self.config.mode, "top_k": self.config.top_k,
            "chunk_top_k": self.config.top_k, "max_total_tokens": self.config.max_tokens,
            "enable_rerank": False})
        if result.get("status") != "success" or not isinstance(result.get("data"), dict):
            if code := _groq_failure(str(result.get("message") or "")):
                raise RetrievalError("RETRIEVAL_PROVIDER_" + code)
            raise RetrievalError("RETRIEVAL_FAILED")
        data = result["data"]
        if not isinstance(data.get("chunks"), list):
            raise RetrievalError("RETRIEVAL_PROTOCOL_ERROR")
        if len(data["chunks"]) > self.config.top_k:
            raise RetrievalError("RETRIEVAL_RESPONSE_LIMIT")
        return data

    def graph(self):
        if not self.ready:
            raise RetrievalError("INDEX_NOT_READY")
        return self._request("GET", "/graphs", params={"label": "*", "max_depth": 2, "max_nodes": 100})

    def cleanup(self, *, budget: float = 10):
        """Return a safe issue code or None; never equate scheduling with deletion."""
        self.ready = False
        end = time.monotonic() + budget
        try:
            if not self.track_id:
                # POST may have succeeded without ACK: leave server quarantined.
                if self.state["phase"] == "SUBMITTING_UNKNOWN_UNTIL_ACK":
                    self._save("CLEANUP_PENDING_UNKNOWN_SUBMISSION")
                    return "CLEANUP_PENDING"
                self._save("NO_INGESTION_ACKNOWLEDGED")
                return None
            tracks = [(track["track_id"], set(track["sources"])) for track in self.tracks]
            while True:
                docs = [doc for track, sources in tracks for doc in self._track(track, sources, deadline=end)]
                if len(self.ids) == len(self.registry_sources) and all(
                    doc.get("status") in {"processed", "failed"} for doc in docs
                ):
                    break
                # A provider failure can stop a batch before other acknowledged
                # documents finish updating their status.
                self._pause(end, code="CLEANUP_PENDING")
            if docs:
                response = self._request("DELETE", "/documents/delete_document", deadline=end,
                                         json={"doc_ids": sorted(self.ids.values()),
                                               "delete_file": False, "delete_llm_cache": True})
                if response.get("status") != "deletion_started":
                    raise RetrievalError("CLEANUP_PENDING")
                while any(self._track(track, sources, deadline=end) for track, sources in tracks):
                    self._pause(end)
            while True:
                health = self._request("GET", "/health", deadline=end)
                counts = self._request("GET", "/documents/status_counts", deadline=end).get("status_counts")
                if not isinstance(counts, dict) or not counts or any(type(v) is not int for v in counts.values()):
                    raise RetrievalError("CLEANUP_PENDING")
                if not (health.get("pipeline_busy") or health.get("pipeline_active") or any(counts.values())):
                    break
                if not docs:
                    raise RetrievalError("CLEANUP_PENDING")
                # Upstream can drop the last track row before its background deletion
                # clears the pipeline flag and persists storage.
                self._pause(end, code="CLEANUP_PENDING")
            self._save("DELETION_CONFIRMED_SERVER_STILL_RESERVED")
            return None
        except RetrievalError:
            self._save("CLEANUP_PENDING")
            return "CLEANUP_PENDING"
        finally:
            self.close()

    def close(self):
        if not self.closed:
            try:
                if self.http is not None:
                    self.http.close()
            finally:
                self.closed = True
                unlock_file(self._lock_stream)
                self._lock_stream = None
