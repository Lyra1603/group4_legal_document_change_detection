import json
from pathlib import Path
import tempfile
import unittest
from time import monotonic
from functools import partial
from unittest.mock import patch

import httpx
from docx import Document

from backend.app.config import LightRAGConfig
from backend.app.context.chunk_builder import build_chunks
from backend.app.context.corpus_ingest import (
    CorpusEvidenceRegistry, discover_docx, load_or_create_manifest,
    parse_corpus_file, query_indexed_corpus, run_corpus_ingest, save_manifest, snapshot_id, source_map_entry,
)
from backend.app.context.lightrag_client import LightRAGClient, RetrievalError
from test.context_suite.support import ContractServer, sample


class CorpusIngestTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "docs"
        self.root.mkdir()
        self.docx = self.root / "sample.docx"
        document = Document()
        document.add_paragraph("Điều 1. Phạm vi")
        document.add_paragraph("Văn bản điều chỉnh hoạt động thử nghiệm.")
        document.save(self.docx)

    def test_discovery_snapshot_and_source_mapped_parser_chunks(self):
        files = discover_docx(self.root)
        self.assertEqual([item[0] for item in files], ["sample.docx"])
        before = snapshot_id(files)
        parsed = parse_corpus_file(self.root, *files[0], "corpus_123", 1000)
        self.assertTrue(parsed.chunks)
        self.assertEqual(parsed.chunks[0].document_id, parsed.chunks[-1].document_id)
        self.assertTrue(all(chunk.source_ref.startswith("block:") for chunk in parsed.chunks))
        self.assertEqual(len(source_map_entry(parsed)), len(parsed.chunks))

        extra = self.root / "nested"
        extra.mkdir()
        Document().save(extra / "second.docx")
        self.assertNotEqual(before, snapshot_id(discover_docx(self.root)))

    def test_manifest_is_snapshot_and_workspace_scoped_and_atomic(self):
        files = discover_docx(self.root)
        path = Path(self.temporary.name) / "manifest.json"
        config = {"workspace": "test_workspace"}
        manifest = load_or_create_manifest(path, files, config, 10)
        save_manifest(path, manifest)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["snapshot_id"], snapshot_id(files))
        with self.assertRaisesRegex(ValueError, "MANIFEST_SCOPE_MISMATCH"):
            load_or_create_manifest(path, files, {"workspace": "other_workspace"}, 10)

    def test_evidence_registry_strips_exact_header_and_rechecks_docx_version(self):
        files = discover_docx(self.root)
        relative, path, digest = files[0]
        parsed = parse_corpus_file(self.root, relative, path, digest,
                                   "corpus_1234567890abcdef12345678", 1000)
        manifest = {
            "snapshot_id": "1234567890abcdef1234567890abcdef",
            "files": {relative: {"document_id": parsed.document_id, "version": digest,
                                "indexed_chunks": len(parsed.chunks),
                                "source_map": source_map_entry(parsed)}}}
        registry = CorpusEvidenceRegistry(self.root, manifest)
        chunk = parsed.chunks[0]
        evidence = registry.evidence({"file_path": chunk.file_source, "content": chunk.indexed_text})
        self.assertEqual(evidence["document_id"], parsed.document_id)
        self.assertEqual(evidence["quote"], chunk.text)
        self.assertEqual(evidence["relative_path"], relative)
        self.assertEqual(evidence["version"], digest)
        self.assertEqual(evidence["source_refs"], list(chunk.source_refs))
        for invalid in ("", "\\n  ", "a fabricated conclusion", chunk.indexed_text.replace(digest, "bad")):
            with self.assertRaises(ValueError):
                registry.evidence({"file_path": chunk.file_source, "content": invalid})
        path.write_bytes(path.read_bytes() + b"revision")
        with self.assertRaisesRegex(ValueError, "SOURCE_VERSION_MISMATCH"):
            registry.evidence({"file_path": chunk.file_source, "content": chunk.indexed_text})

    def test_light_rag_batches_resume_without_duplicate_post(self):
        documents, versions, _, _ = sample()
        chunks = build_chunks("corpus_test", documents, versions, max_chunks=100)
        config = LightRAGConfig("http://contract-double:9621", "demo", max_chunks=2,
                                poll_interval=.001)
        server = ContractServer()
        ledger_dir = Path(self.temporary.name) / "ledger"
        first = LightRAGClient(config, "corpus_test", ledger_dir,
                               deadline=monotonic() + 5,
                               transport=httpx.MockTransport(server))
        first.index_batch(chunks[:2])
        first.index_batch(chunks[2:])
        self.assertTrue(first.ready)
        self.assertEqual(server.calls.count(("POST", "/documents/texts")), 2)
        first.close()

        resumed = LightRAGClient(config, "corpus_test", ledger_dir,
                                 deadline=monotonic() + 5,
                                 transport=httpx.MockTransport(server), resume=True)
        self.assertTrue(resumed.ready)
        resumed.index_batch(chunks[:2])
        self.assertEqual(server.calls.count(("POST", "/documents/texts")), 2)
        self.assertTrue(resumed.query("find source")["chunks"])
        resumed.close()

    def test_corpus_run_indexes_two_files_resumes_and_traces_distinct_batches(self):
        second = self.root / "nested"
        second.mkdir()
        document = Document()
        document.add_paragraph("Điều 2. Nghĩa vụ")
        document.add_paragraph("Bên tham gia phải lưu hồ sơ.")
        document.save(second / "second.docx")
        files = discover_docx(self.root)
        snapshot = snapshot_id(files)
        config = LightRAGConfig("http://contract-double:9621", "demo", max_chunks=2,
                                max_chunk_chars=1000, poll_interval=.001)
        server = ContractServer()
        manifest = Path(self.temporary.name) / "persistent" / "manifest.json"
        report = Path(self.temporary.name) / "persistent" / "run.json"

        first = run_corpus_ingest(self.root, manifest, report, config, batch_size=1,
                                  deadline_seconds=30, query="tìm nghĩa vụ",
                                  transport=httpx.MockTransport(server))
        self.assertEqual(first["indexed_files"], 2)
        self.assertEqual(first["retrieval"]["distinct_documents"], 2)
        self.assertEqual(first["retrieval"]["distinct_batches"], 2)
        posts = server.calls.count(("POST", "/documents/texts"))

        second_report = run_corpus_ingest(self.root, manifest,
                                          manifest.with_name("second-run.json"), config,
                                          batch_size=1, deadline_seconds=30,
                                          transport=httpx.MockTransport(server))
        self.assertEqual(second_report["indexed_files"], 2)
        self.assertEqual(server.calls.count(("POST", "/documents/texts")), posts)
        self.assertEqual(second_report["state"], "READY")


    def test_attached_index_checks_same_tracks_and_never_submits_documents(self):
        config = LightRAGConfig("http://contract-double:9621", "demo", poll_interval=.001)
        server = ContractServer()
        manifest = self.root.parent / "manifest.json"
        transport = httpx.MockTransport(server)
        run_corpus_ingest(self.root, manifest, self.root.parent / "run.json", config, transport=transport)
        posts = server.calls.count(("POST", "/documents/texts"))
        import backend.app.context.corpus_ingest as corpus
        with patch.object(corpus, "LightRAGClient", partial(LightRAGClient, transport=transport)):
            result = query_indexed_corpus(self.root, manifest, config, "tìm văn bản")
            self.assertEqual(result["source_kind"], "INDEXED_DOCX")
            self.assertEqual(result["evidence"][0]["relative_path"], "sample.docx")
            self.assertEqual(server.calls.count(("POST", "/documents/texts")), posts)
            self.docx.write_bytes(b"changed")
            with self.assertRaisesRegex(RetrievalError, "RETRIEVAL_SOURCE_MISMATCH"):
                query_indexed_corpus(self.root, manifest, config, "tìm văn bản")

    def test_catalog_limits_ingestion_and_preserves_pocs_dataset_id(self):
        catalog = self.root / "catalog.csv"
        catalog.write_text("id,download_status,download_path\n123,success,sample.docx\n",
                           encoding="utf-8")
        (self.root / "unverified.docx").write_bytes(self.docx.read_bytes())
        root = Path(self.temporary.name)
        config = LightRAGConfig("http://contract-double:9621", "demo", poll_interval=.001)
        report = run_corpus_ingest(self.root, root / "manifest.json", root / "report.json",
                                   config, catalog=catalog, query="thử nghiệm",
                                   transport=httpx.MockTransport(ContractServer()))
        self.assertEqual(report["indexed_files"], 1)
        evidence, = report["retrieval"]["evidence"]
        self.assertEqual(evidence["document_id"], "dataset:123")
        self.assertEqual(evidence["relative_path"], "sample.docx")

    def test_lost_post_ack_and_http_429_are_not_replayed(self):
        for behavior, expected in (("lost_ack", "RETRIEVAL_TIMEOUT"), ("rate", "INDEX_PROVIDER_RATE_LIMITED")):
            with self.subTest(behavior=behavior):
                server = ContractServer(behavior=behavior)
                posts = []
                def send(request):
                    if request.method == "POST" and request.url.path == "/documents/texts":
                        posts.append(request)
                        if behavior == "rate":
                            return httpx.Response(429)
                    return server(request)
                config = LightRAGConfig("http://contract-double:9621", "demo", poll_interval=.001)
                folder = Path(self.temporary.name) / behavior
                kwargs = dict(transport=httpx.MockTransport(send))
                run = run_corpus_ingest(self.root, folder / "manifest.json", folder / "run.json", config, **kwargs)
                self.assertEqual(run["fatal_error"], expected)
                self.assertEqual(run["state"], "INTERRUPTED")
                with self.assertRaisesRegex(RetrievalError, "INDEX_SUBMISSION_UNCERTAIN"):
                    run_corpus_ingest(self.root, folder / "manifest.json", folder / "run.json", config, **kwargs)
                self.assertEqual(len(posts), 1)

    def test_provider_429_after_ack_keeps_track_and_prevents_duplicate_post(self):
        server = ContractServer()
        def send(request):
            response = server(request)
            if request.url.path.startswith("/documents/track_status/"):
                data = response.json()
                for doc in data["documents"]:
                    doc.update(status="failed", error_msg="upstream returned 429")
                return httpx.Response(200, json=data)
            return response
        root = Path(self.temporary.name)
        cfg = LightRAGConfig("http://contract-double:9621", "demo", poll_interval=.001)
        args = (self.root, root / "manifest.json", root / "run.json", cfg)
        for _ in range(2):
            report = run_corpus_ingest(*args, transport=httpx.MockTransport(send))
            self.assertEqual(report["fatal_error"], "INDEX_PROVIDER_RATE_LIMITED")
            self.assertEqual(report["ingestion_batches"][0]["track_id"], "track-demo")
        self.assertEqual(server.calls.count(("POST", "/documents/texts")), 1)

    def test_resume_polling_for_acknowledged_batch_even_while_server_is_busy(self):
        server = ContractServer()
        unavailable = True
        def send(request):
            if unavailable and request.url.path.startswith("/documents/track_status/"):
                return httpx.Response(403)
            response = server(request)
            if not unavailable and request.url.path == "/health":
                return httpx.Response(200, json={**response.json(), "pipeline_busy": True})
            return response
        root = Path(self.temporary.name)
        cfg = LightRAGConfig("http://contract-double:9621", "demo", poll_interval=.001)
        args = (self.root, root / "manifest.json", root / "run.json", cfg)
        first = run_corpus_ingest(*args, transport=httpx.MockTransport(send))
        self.assertEqual(first["state"], "INTERRUPTED")
        unavailable = False
        finished = run_corpus_ingest(*args, transport=httpx.MockTransport(send))
        self.assertEqual(finished["state"], "READY")
        self.assertEqual(server.calls.count(("POST", "/documents/texts")), 1)


if __name__ == "__main__":
    unittest.main()
