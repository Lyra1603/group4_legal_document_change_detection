"""Deterministic HTTP CONTRACT DOUBLE. This is NOT a LightRAG service."""
from copy import deepcopy
import json
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parents[2]


def sample():
    fixture = json.loads((ROOT / "test/fixtures/reports/common_contract.json").read_text(encoding="utf-8"))
    documents = list(fixture["documents"].values())
    # Same article title and text, but a different reference document/version.
    duplicate = deepcopy(documents[-1])
    duplicate.update(document_id="ref_2", filename="reference_other_version.docx")
    documents.append(duplicate)
    versions = {d["document_id"]: "fixture-version-1" for d in documents}
    versions["ref_2"] = "fixture-version-2"
    item = deepcopy(fixture["report"]["results"][0]["amendment"])
    return documents, versions, item, fixture


class ContractServer:
    """Only implements response shapes inspected at the pinned upstream commit."""
    def __init__(self, workspace="demo", behavior="normal"):
        self.workspace, self.behavior = workspace, behavior
        self.records = []
        self.tracks = {}
        self.track_counter = 0
        self.calls = []
        self.deleted = []
        self.queries = []

    def __call__(self, request):
        path = request.url.path
        self.calls.append((request.method, path))
        body = json.loads(request.content) if request.content else {}
        if path == "/health":
            return httpx.Response(200, json={"status": "healthy", "core_version": "1.5.7",
                                           "configuration": {"workspace": self.workspace},
                                           "pipeline_busy": False, "pipeline_active": False})
        if path == "/documents/status_counts":
            return httpx.Response(200, json={"status_counts": {"processed": len(self.records), "pending": 0}})
        if path == "/documents/texts":
            batch = [{"id": f"doc-{len(self.records)+i}", "file_path": s, "content": t,
                             "status": "pending" if self.behavior == "pending" else "processed"}
                            for i, (s, t) in enumerate(zip(body["file_sources"], body["texts"]))]
            self.records.extend(batch)
            self.track_counter += 1
            track_id = "track-demo" if self.track_counter == 1 else f"track-demo-{self.track_counter}"
            self.tracks[track_id] = batch
            if self.behavior == "lost_ack":
                raise httpx.ReadTimeout("contract double lost ack", request=request)
            return httpx.Response(200, json={"status": "success", "track_id": track_id})
        if path.startswith("/documents/track_status/"):
            track_id = path.rsplit("/", 1)[-1]
            if track_id not in self.tracks:
                return httpx.Response(404, json={"error": "unknown track"})
            docs = self.tracks[track_id]
            if self.behavior == "cleanup_inflight":
                self.behavior = "normal"
                docs = [{**doc, "status": "processing"} for doc in docs]
            return httpx.Response(200, json={"track_id": track_id, "documents": docs,
                                           "total_count": len(docs), "status_summary": {}})
        if path == "/query/data":
            self.queries.append(body['query'])
            if self.behavior == "timeout":
                raise httpx.ReadTimeout("contract double timeout", request=request)
            if self.behavior == "groq_wait":
                return httpx.Response(500, json={"detail": "GROQ_RATE_LIMIT_WAIT"})
            if self.behavior == "groq_daily":
                return httpx.Response(200, json={"status": "fail", "message": "GROQ_DAILY_LIMIT"})
            chunks = [{"file_path": r["file_path"], "content": r["content"],
                       "chunk_id": f"chunk-{i}", "reference_id": str(i)}
                      for i, r in enumerate(self.records)]
            if self.behavior == "empty":
                chunks = []
            if self.behavior == "foreign":
                chunks[0]["file_path"] = "foreign_comparison.txt"
            if self.behavior == "paraphrase":
                chunks[0]["content"] = "A fabricated legal conclusion."
            return httpx.Response(200, json={"status": "success", "message": "CONTRACT DOUBLE",
                                           "data": {"chunks": chunks, "entities": [], "relationships": [], "references": []},
                                           "metadata": {"test_double": True}})
        if path == "/documents/delete_document":
            if self.behavior == "cleanup_busy":
                return httpx.Response(200, json={"status": "busy", "doc_id": "", "message": "busy"})
            self.deleted.extend(body["doc_ids"])
            self.records = [r for r in self.records if r["id"] not in body["doc_ids"]]
            for track_id, docs in self.tracks.items():
                self.tracks[track_id] = [r for r in docs if r["id"] not in body["doc_ids"]]
            return httpx.Response(200, json={"status": "deletion_started", "doc_id": "", "message": "scheduled"})
        if path == "/graphs":
            return httpx.Response(200, json={"nodes": [], "edges": [], "test_double": True})
        return httpx.Response(404, json={"error": "unknown contract double route"})
