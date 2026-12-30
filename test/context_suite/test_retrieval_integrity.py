"""Offline source-integrity regressions for DOCX retrieval."""
from collections import OrderedDict
from dataclasses import replace
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import httpx
from docx import Document

from backend.app.change_analysis.text_diff import compute_text_diff
from backend.app.config import LightRAGConfig
from backend.app.context import corpus_ingest as corpus
from backend.app.context.chunk_builder import build_chunks, pack_adjacent_chunks, split_long_chunks
from backend.app.context.context_builder import build_context
from backend.app.context.source_registry import SourceRegistry
from backend.app.schemas.report_validation import validate_sources
from test.context_suite.support import ContractServer, sample


def hit(chunk, quote=None):
    return dict(file_path=chunk.file_source, content=chunk.indexed_text if quote is None else quote)


class ComparisonEvidenceTests(unittest.TestCase):
    def setUp(self):
        texts = ["Điều 1. Phạm vi", "1. Thời hạn\nnộp hồ sơ là 30 ngày.",
                 "2. Hồ sơ nộp trực tiếp.", "Điều 2. Phạm vi"]
        document = dict(document_id="v1", role="BASE", file_type="DOCX", filename="gốc.docx",
                        blocks=[dict(source_ref=f"block:{i}", text=t) for i, t in enumerate(texts, 1)])
        self.chunk, = pack_adjacent_chunks(build_chunks("c", [document], {"v1": "v"}), 1000)
        self.registry = SourceRegistry([self.chunk], [document])

    def test_exact_block_range_with_embedded_newline(self):
        for quote, refs in [
            ("Thời hạn\nnộp hồ sơ", ["block:2"]),
            ("30 ngày.\n2. Hồ sơ", ["block:2", "block:3"]),
            (self.chunk.text, list(self.chunk.source_refs)),
        ]:
            with self.subTest(quote=quote):
                ref = self.registry.evidence(hit(self.chunk, quote))
                self.assertEqual(ref["source_refs"], refs)
                self.assertEqual(ref["quote"], quote)
                validate_sources(ref, self.registry.documents)

    def test_ambiguous_excerpt_and_nonliteral_edits_rejected(self):
        for quote in ("Phạm vi", "Thời hạn nộp hồ sơ", "nộp hồ sơ là 15 ngày.", "POCS_SOURCE fake\n30 ngày."):
            with self.subTest(quote=quote), self.assertRaises(ValueError):
                self.registry.evidence(hit(self.chunk, quote))

    def test_duplicate_hits_do_not_merge_versions_or_repeat_context(self):
        documents, versions, item, _ = sample()
        chunks = build_chunks("c", documents, versions)
        registry = SourceRegistry(chunks, documents)
        first, other = chunks[-2:]
        client = Mock()
        hits = [hit(first), hit(first, first.text), hit(other)]
        client.query.return_value = {"chunks": hits}
        result = build_context(item, registry, client, text_diff=compute_text_diff(item))
        self.assertEqual([e["document_id"] for e in result.verified_evidence], ["ref_1", "ref_2"])
        self.assertEqual(result.amendment["context"]["general_context"].count(first.text), 2)
        for invalid in [hit(first, "ngụy tạo"), {"file_path": [], "content": first.text}, hit(chunks[0])]:
            client.query.return_value = {"chunks": [*hits, invalid]}
            result = build_context(item, registry, client, text_diff=compute_text_diff(item),
                                   accepted_sources={first.file_source, other.file_source})
            self.assertEqual(result.issues[0]["code"], "RETRIEVAL_SOURCE_REJECTED")
            self.assertEqual(result.amendment["context"], item["context"])
            self.assertFalse(result.verified_evidence)

    def test_repeated_segments_keep_distinct_index_content_and_literal_evidence(self):
        document = dict(document_id="v1", role="BASE", file_type="DOCX", filename="gốc.docx",
                        blocks=[dict(source_ref="block:1", text="A" * 192)])
        chunks = split_long_chunks(build_chunks("c", [document], {"v1": "v"}), 64)
        self.assertEqual(len({c.indexed_text for c in chunks}), 3)
        registry = SourceRegistry(chunks, [document])
        for chunk in chunks:
            self.assertEqual(registry.evidence(hit(chunk))["quote"], "A" * 64)

    def test_invalid_split_limit_cannot_loop(self):
        with self.assertRaises(ValueError):
            split_long_chunks([self.chunk], 0)

    def test_registry_rejects_duplicate_reader_ids(self):
        document = self.registry.documents["v1"]
        document["blocks"].append(document["blocks"][0])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            SourceRegistry([self.chunk], [document])


class CorpusEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "thử nghiệm.docx"
        doc = Document()
        for text in ["Điều 1. Thời hạn", "Nộp hồ sơ trong 30 ngày.", "Điều 2. Thời hạn",
                     "Chỉ nộp bản chính. " * 4 + "Đoạn cuối riêng biệt."]:
            doc.add_paragraph(text)
        doc.save(self.path)
        files = corpus.discover_docx(self.root)
        snapshot = corpus.snapshot_id(files)
        parsed = corpus.parse_corpus_file(self.root, *files[0], "corpus_" + snapshot[:24], 64)
        self.chunks = parsed.chunks
        self.manifest = corpus.new_manifest(files, snapshot, {"workspace": "demo", "max_chunk_chars": 64}, 8)
        self.entry = self.manifest["files"][self.path.name]
        self.entry.update(source_map=corpus.source_map_entry(parsed), indexed_chunks=len(self.chunks))
        self.registry = corpus.CorpusEvidenceRegistry(self.root, self.manifest)

    def test_reparse_once_per_query_and_recheck_next_time(self):
        chunk = self.chunks[0]
        hits = [hit(chunk, "Nộp hồ sơ"), hit(chunk, "Nộp hồ sơ"), hit(chunk, "hạn\nNộp hồ sơ")]
        with patch.object(corpus, "parse_docx", wraps=corpus.parse_docx) as parse:
            evidence = self.registry.evidence_batch(hits)
            self.assertEqual(parse.call_count, 1)
        self.assertEqual([e["source_refs"] for e in evidence], [["block:2"], ["block:1", "block:2"]])
        self.path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SOURCE_VERSION_MISMATCH"):
            self.registry.evidence_batch(hits)

    def test_map_tampering_and_same_block_different_segment_rejected(self):
        first, tail = self.chunks[-2:]
        self.assertEqual(first.source_refs, tail.source_refs)
        with self.assertRaisesRegex(ValueError, "RETRIEVAL_QUOTE_NOT_LITERAL_SOURCE"):
            self.registry.evidence(hit(first, "riêng biệt"))
        self.entry["source_map"][0]["source_refs"] = ["block:2"]
        with self.assertRaisesRegex(ValueError, "SOURCE_MAP_INVALID"):
            self.registry.evidence(hit(self.chunks[0], "Nộp hồ sơ"))

    def test_oversized_block_is_indexed_and_counted_once(self):
        server = ContractServer()
        config = LightRAGConfig("http://contract-double:9621", "demo", max_chunk_chars=64)
        run = corpus.run_corpus_ingest(self.root, self.root / "manifest.json", self.root / "run.json",
                                       config, query="Nộp hồ sơ", transport=httpx.MockTransport(server))
        self.assertEqual(run["state"], "READY")
        self.assertEqual(run["indexed_source_blocks"], 4)
        self.assertEqual(run["indexed_segments"], len(self.chunks))
        self.assertTrue(all(len(c.text) <= 64 for c in self.chunks))
        self.assertTrue(run["retrieval"]["verified"])

    def test_cached_query_respects_retrieval_mode_and_limits(self):
        server = ContractServer()
        transport = httpx.MockTransport(server)
        config = LightRAGConfig("http://contract-double:9621", "demo")
        manifest = self.root / "manifest.json"
        corpus.run_corpus_ingest(self.root, manifest, self.root / "run.json", config, transport=transport)
        cache = OrderedDict()
        with patch.object(corpus, "LightRAGClient", partial(corpus.LightRAGClient, transport=transport)):
            for cfg in (config, config, replace(config, top_k=2), replace(config, mode="naive"),
                        replace(config, max_tokens=500)):
                corpus.query_indexed_corpus(self.root, manifest, cfg, "hồ sơ", query_cache=cache)
        self.assertEqual(len(server.queries), 4)
