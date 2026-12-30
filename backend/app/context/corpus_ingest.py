"""Resumable, source-preserving DOCX corpus ingestion helpers."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlsplit

from ..document_processing.parser.legal_structure_parser import parse_docx
from ..schemas.contracts import ExtractedDocument
from ..schemas.report_validation import validate_payload
from .corpus_snapshot import capture_binding, require_binding, verify_manifest_binding
from .chunk_builder import SourceChunk, build_chunks, pack_adjacent_chunks, split_long_chunks
from .lightrag_client import LightRAGClient, RetrievalError, UPSTREAM_COMMIT, lock_file, unlock_file
from .source_registry import literal_evidence

FORMAT = "pocs-lightrag-corpus-v1"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def discover_docx(root: Path) -> list[tuple[str, Path, str]]:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("CORPUS_ROOT_INVALID")
    files = []
    for path in root.rglob("*"):
        if path.is_symlink() or not path.is_file() or path.suffix.casefold() != ".docx":
            continue
        relative = path.relative_to(root).as_posix()
        if "\n" in relative or "\r" in relative:
            raise ValueError("CORPUS_PATH_INVALID")
        files.append((relative, path, sha256_file(path)))
    return sorted(files, key=lambda item: (item[0].casefold(), item[0]))


def snapshot_id(files: list[tuple[str, Path, str]], document_ids=None) -> str:
    value = "\n".join(f"{relative}\0{digest}\0{(document_ids or {}).get(relative, '')}"
                      for relative, _, digest in files)
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def stable_document_id(relative: str) -> str:
    return "doc_" + hashlib.sha256(relative.encode("utf-8")).hexdigest()[:24]


def catalog_document_ids(root: Path, catalog: Path, *, repo_root=None) -> dict[str, str]:
    """Select only CSV success rows mapped to an exact in-scope DOCX."""
    repo = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parents[3]
    result = {}
    used = set()
    with catalog.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["download_status"] != "success":
                continue
            raw = Path(row["download_path"])
            found = {p for p in ((repo / raw).resolve(), (root / raw).resolve())
                     if p.is_relative_to(root) and p.suffix.lower() == ".docx" and p.is_file()}
            if not found:
                continue
            relative = min(found).relative_to(root).as_posix()
            identity = "dataset:" + row["id"]
            if len(found) != 1 or not row["id"] or relative in result or identity in used:
                raise ValueError("CORPUS_CATALOG_IDENTITY_AMBIGUOUS")
            result[relative] = identity
            used.add(identity)
    return result


@dataclass(frozen=True)
class ParsedCorpusFile:
    relative_path: str
    document_id: str
    version: str
    chunks: list[SourceChunk]
    warnings: list[str]


def parse_corpus_file(root: Path, relative: str, path: Path, digest: str,
                      corpus_id: str, max_chunk_chars: int, document_id=None) -> ParsedCorpusFile:
    document_id = document_id or stable_document_id(relative)
    parsed = parse_docx(path, document_id=document_id)
    if sha256_file(path) != digest:
        raise ValueError("CORPUS_CHANGED_DURING_READ")
    chunks = _corpus_chunks(parsed, document_id, relative, digest, corpus_id, max_chunk_chars)
    return ParsedCorpusFile(relative, document_id, digest, chunks,
                            sorted({str(w.get("code", "PARSER_WARNING"))
                                    for w in parsed.get("warnings", [])}))


def _corpus_chunks(parsed, document_id, relative, digest, corpus_id, max_chunk_chars):
    """Reproduce exactly the same segment boundaries at ingestion and retrieval."""
    blocks = [{"source_ref": item["source_ref"], "text": item["text"]}
              for item in parsed.get("source_blocks", [])]
    if not blocks or not any(block["text"].strip() for block in blocks):
        raise ValueError("NO_READABLE_TEXT")
    document: ExtractedDocument = {
        "document_id": document_id,
        "role": "REFERENCE",
        "filename": Path(relative).name,
        "file_type": "DOCX",
        "blocks": blocks,
    }
    validate_payload(ExtractedDocument, document)
    chunks = build_chunks(corpus_id, [document], {document_id: digest},
                          max_chunks=len(blocks), max_chars=max(len(b["text"]) for b in blocks))
    return split_long_chunks(pack_adjacent_chunks(chunks, max_chunk_chars), max_chunk_chars)


def source_map_entry(parsed: ParsedCorpusFile) -> list[dict]:
    return [{"file_source": chunk.file_source, "document_id": chunk.document_id,
             "version": chunk.version, "source_refs": list(chunk.source_refs)}
            for chunk in parsed.chunks]


def new_manifest(files: list[tuple[str, Path, str]], snapshot: str,
                 config: dict, batch_size: int, document_ids=None) -> dict:
    return {
        "format": FORMAT,
        "snapshot_id": snapshot,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "updated_at": None,
        "workspace": config["workspace"],
        "upstream_commit": UPSTREAM_COMMIT,
        "batch_size": batch_size,
        "max_chunk_chars": config.get("max_chunk_chars"),
        "endpoint_hash": config.get("endpoint_hash"),
        "state": "PENDING",
        "total_files": len(files),
        "files": {
            relative: {"document_id": (document_ids or {}).get(relative) or stable_document_id(relative), "version": digest,
                       "status": "PENDING", "indexed_chunks": 0, "chunk_count": None,
                       "source_map": [], "warnings": [], "error": None}
            for relative, _, digest in files
        },
    }


def load_or_create_manifest(path: Path, files: list[tuple[str, Path, str]],
                            config: dict, batch_size: int, document_ids=None, corpus_binding=None) -> dict:
    snapshot = snapshot_id(files, document_ids)
    if path.exists():
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise ValueError("MANIFEST_INVALID") from None
        if (not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict)
                or any(not isinstance(entry, dict) for entry in manifest["files"].values())):
            raise ValueError("MANIFEST_INVALID")
        if (manifest.get("format") != FORMAT or manifest.get("snapshot_id") != snapshot
                or manifest.get("workspace") != config["workspace"]
                or manifest.get("batch_size") != batch_size
                or manifest.get("max_chunk_chars") != config.get("max_chunk_chars")
                or manifest.get("endpoint_hash") != config.get("endpoint_hash")
                or set(manifest.get("files", {})) != {relative for relative, _, _ in files}):
            raise ValueError("MANIFEST_SCOPE_MISMATCH")
        if corpus_binding is not None:
            require_binding(manifest.get("corpus_binding"), corpus_binding)
        return manifest
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = new_manifest(files, snapshot, config, batch_size, document_ids)
    if corpus_binding is not None:
        manifest["corpus_binding"] = corpus_binding
    return manifest


def save_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


class CorpusEvidenceRegistry:
    """Resolve retrieval paths lazily and verify returned text against DOCX blocks."""
    def __init__(self, root: Path, manifest: dict, tracks: list[dict] | None = None):
        self.root = root.resolve(strict=True)
        self.snapshot_id = manifest["snapshot_id"]
        self.max_chunk_chars = manifest.get("max_chunk_chars", 12000)
        if type(self.max_chunk_chars) is not int or self.max_chunk_chars <= 0:
            raise ValueError("SOURCE_MAP_INVALID")
        self.sources = {}
        self.files = manifest["files"]
        self.batch_for_source = {}
        for track in tracks or []:
            for source in track.get("sources", []):
                self.batch_for_source[source] = track.get("track_id")
        for relative, entry in self.files.items():
            indexed = entry.get("indexed_chunks", 0)
            for index, source in enumerate(entry.get("source_map", [])):
                if index >= indexed:
                    continue
                key = source.get("file_source")
                if not isinstance(key, str) or key in self.sources:
                    raise ValueError("SOURCE_MAP_INVALID")
                self.sources[key] = (relative, entry, source)

    def evidence(self, retrieved: dict) -> dict:
        return self._evidence(retrieved, {})

    def evidence_batch(self, hits: list[dict]) -> list[dict]:
        # Keep parsed data only for this query. Repeated queries must reopen
        # and revalidate the file, even if the provider response was cached.
        documents, evidence = {}, []
        for hit in hits:
            ref = self._evidence(hit, documents)
            if ref not in evidence:
                evidence.append(ref)
        return evidence

    def _evidence(self, retrieved, documents):
        source = retrieved.get("file_path") if isinstance(retrieved, dict) else None
        content = retrieved.get("content") if isinstance(retrieved, dict) else None
        if not isinstance(source, str) or source not in self.sources or not isinstance(content, str):
            raise ValueError("RETRIEVAL_SOURCE_REJECTED")
        relative, entry, metadata = self.sources[source]
        if relative not in documents:
            documents[relative] = self._reopen(relative, entry)
        blocks, chunks = documents[relative]
        chunk = chunks.get(source)
        if (chunk is None or metadata.get("document_id") != entry["document_id"]
                or metadata.get("version") != entry["version"]
                or metadata.get("source_refs") != list(chunk.source_refs)):
            raise ValueError("SOURCE_MAP_INVALID")
        try:
            evidence = literal_evidence(chunk, content, blocks)
        except ValueError:
            raise ValueError("RETRIEVAL_QUOTE_NOT_LITERAL_SOURCE") from None
        return dict(**evidence, relative_path=relative, version=entry["version"],
                    batch_id=self.batch_for_source.get(source))

    def _reopen(self, relative, entry):
        try:
            path = (self.root / Path(*relative.split("/"))).resolve(strict=True)
        except OSError:
            raise ValueError("SOURCE_REOPEN_FAILED") from None
        if self.root not in path.parents:
            raise ValueError("SOURCE_PATH_ESCAPE")
        try:
            digest = sha256_file(path)
        except OSError:
            raise ValueError("SOURCE_REOPEN_FAILED") from None
        if digest != entry["version"]:
            raise ValueError("SOURCE_VERSION_MISMATCH")
        try:
            parsed = parse_docx(path, document_id=entry["document_id"])
            current_digest = sha256_file(path)
        except Exception:
            raise ValueError("SOURCE_REOPEN_FAILED") from None
        if current_digest != digest:
            raise ValueError("SOURCE_VERSION_MISMATCH")
        blocks = {block["source_ref"]: block["text"] for block in parsed["source_blocks"]}
        chunks = _corpus_chunks(parsed, entry["document_id"], relative, digest,
                                "corpus_" + self.snapshot_id[:24], self.max_chunk_chars)
        return blocks, {c.file_source: c for c in chunks}


def query_indexed_corpus(root, manifest_path, config, query, *, catalog=None, expected_binding=None,
                         repo_root=None, deadline=None, query_cache=None):
    """Verify the workspace and query its ready tracks without reindexing."""
    if not manifest_path.is_file():
        raise RetrievalError("CORPUS_MANIFEST_NOT_READY")
    try:
        manifest_lock = lock_file(manifest_path.with_name(manifest_path.name + ".lock"))
    except OSError:
        raise RetrievalError("CORPUS_MANIFEST_NOT_READY") from None
    try:
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if (manifest["format"] != FORMAT or manifest["state"] != "READY"
                    or manifest["workspace"] != config.workspace or manifest["upstream_commit"] != UPSTREAM_COMMIT):
                raise ValueError("manifest is not ready for this workspace")
            snapshot = manifest["snapshot_id"]
            ledger_dir = manifest_path.parent / "client-ledger"
            if not re.fullmatch(r"[0-9a-f]{64}", snapshot) or not ledger_dir.is_dir():
                raise ValueError("invalid snapshot or ledger")
        except (OSError, ValueError, KeyError, TypeError):
            raise RetrievalError("CORPUS_MANIFEST_NOT_READY") from None
        if catalog is not None or manifest.get("corpus_binding") is not None or expected_binding is not None:
            try:
                if catalog is None:
                    raise ValueError("CORPUS_BINDING_REQUIRED")
                binding = capture_binding(root, catalog)
                files = discover_docx(root)
                document_ids = catalog_document_ids(root, catalog, repo_root=repo_root)
                verify_manifest_binding(manifest, binding, files, document_ids)
                if expected_binding is not None:
                    require_binding(expected_binding, binding)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise RetrievalError(str(exc) if isinstance(exc, ValueError) else "CORPUS_BINDING_REQUIRED") from None
        query_deadline = time.monotonic() + 90
        if deadline is not None:
            query_deadline = min(query_deadline, deadline)
        client = LightRAGClient(config, "corpus_" + snapshot[:24], ledger_dir,
                                deadline=query_deadline, resume=True)
        try:
            registry = CorpusEvidenceRegistry(root, manifest, client.tracks)
            indexed = {source for track in client.tracks if track["phase"] == "READY"
                       for source in track["sources"]}
            if client.ledger.stem != manifest.get("endpoint_hash") or not registry.sources or indexed != set(registry.sources):
                raise RetrievalError("RESUME_LEDGER_MANIFEST_MISMATCH")
            # App-local cache, under the manifest lock. Always revalidate the ledger,
            # snapshot and every returned source, even for a repeated query.
            chunks = None
            if query_cache is not None:
                key = (snapshot, manifest["endpoint_hash"], config.workspace,
                       config.mode, config.top_k, config.max_tokens,
                       (expected_binding or {}).get("snapshot_id"), hashlib.sha256(query.encode()).digest())
                chunks = query_cache.get(key)
            if chunks is None:
                chunks = client.query(query)["chunks"]
            evidence = registry.evidence_batch(chunks)
            if not evidence:
                raise RetrievalError("RETRIEVAL_EMPTY")
            if catalog is not None:
                try:
                    require_binding(binding, capture_binding(root, catalog))
                except (OSError, ValueError):
                    raise RetrievalError("CORPUS_SNAPSHOT_MISMATCH") from None
            if query_cache is not None:
                query_cache[key] = chunks
                query_cache.move_to_end(key)
                if len(query_cache) > 64:
                    query_cache.popitem(last=False)
            return dict(evidence=evidence, source_kind="INDEXED_DOCX", snapshot_id=snapshot,
                        corpus_snapshot_id=binding['snapshot_id'] if catalog is not None else None,
                        graph=None, legal_impact_confirmed=False)
        finally:
            client.close()
    except (OSError, ValueError, KeyError, TypeError):
        raise RetrievalError("RETRIEVAL_SOURCE_MISMATCH") from None
    finally:
        unlock_file(manifest_lock)


def run_corpus_ingest(root: Path, manifest_path: Path, report_path: Path,
                      config, *, batch_size: int = 100, deadline_seconds: int = 1800,
                      query: str | None = None, transport=None, catalog: Path | None = None,
                      repo_root: Path | None = None, deadline: float | None = None) -> dict:
    """Index a pinned DOCX snapshot in bounded batches on a dedicated server."""
    manifest_path = manifest_path.resolve()
    report_path = report_path.resolve()
    if manifest_path == report_path:
        raise ValueError("REPORT_MANIFEST_COLLISION")
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    lock = lock_file(manifest_path.with_name(manifest_path.name + ".lock"))
    try:
        return _run_corpus_ingest(root, manifest_path, report_path, config, batch_size,
                                  deadline_seconds, query, transport, catalog, repo_root, deadline)
    finally:
        unlock_file(lock)


def _run_corpus_ingest(root, manifest_path, report_path, config, batch_size,
                       deadline_seconds, query, transport, catalog, repo_root, deadline):
    if not 1 <= batch_size <= config.max_chunks:
        raise ValueError("BATCH_SIZE_OUT_OF_RANGE")
    if not 30 <= deadline_seconds <= 86400:
        raise ValueError("DEADLINE_OUT_OF_RANGE")
    root = root.resolve(strict=True)
    binding = capture_binding(root, catalog) if catalog else None
    document_ids = catalog_document_ids(root, catalog, repo_root=repo_root) if catalog else None
    files = [file for file in discover_docx(root) if document_ids is None or file[0] in document_ids]
    if not files:
        raise ValueError("NO_DOCX_FILES")
    snapshot = snapshot_id(files, document_ids)
    corpus_id = "corpus_" + snapshot[:24]
    safe_config = {"workspace": config.workspace, "max_chunk_chars": config.max_chunk_chars}
    parsed_url = urlsplit(config.base_url)
    port = parsed_url.port or (443 if parsed_url.scheme == "https" else 80)
    normalized = f"{parsed_url.scheme}://{parsed_url.hostname.lower()}:{port}{parsed_url.path.rstrip('/')}"
    endpoint_hash = hashlib.sha256(normalized.encode()).hexdigest()
    safe_config["endpoint_hash"] = endpoint_hash
    ledger_dir = manifest_path.parent / "client-ledger"
    ledger_file = ledger_dir / (endpoint_hash + ".json")
    manifest = load_or_create_manifest(manifest_path, files, safe_config, batch_size, document_ids, binding)
    index_deadline = time.monotonic() + deadline_seconds
    if deadline is not None:
        index_deadline = min(index_deadline, deadline)
    client = LightRAGClient(config, corpus_id, ledger_dir,
                            deadline=index_deadline,
                            resume=ledger_file.exists(), transport=transport)
    report = {"format": "pocs-lightrag-corpus-run-v1", "snapshot_id": snapshot,
              "corpus_snapshot_id": binding['snapshot_id'] if binding else None,
              "code_commit": _git_head(root),
              "workspace": config.workspace, "upstream_commit": UPSTREAM_COMMIT,
              "provider_label": os.getenv("POCS_LIGHTRAG_PROVIDER_LABEL"),
              "model_label": os.getenv("POCS_LIGHTRAG_MODEL_LABEL"),
              "source_review_status": "CORPUS_NOT_INDEPENDENTLY_LEGAL_REVIEWED",
              "legal_correctness_evaluated": False,
              "total_files": len(files), "retrieval": None, "fatal_error": None}
    try:
        ready_sources = {source for track in client.tracks if track["phase"] == "READY"
                         for source in track["sources"]}
        expected_indexed = {
            source["file_source"]
            for entry in manifest["files"].values()
            for index, source in enumerate(entry.get("source_map", []))
            if index < entry.get("indexed_chunks", 0)
        }
        if not expected_indexed <= ready_sources:
            raise RetrievalError("RESUME_LEDGER_MANIFEST_MISMATCH")
        manifest["state"] = "INDEXING"
        save_manifest(manifest_path, manifest)

        for relative, path, digest in files:
            entry = manifest["files"][relative]
            if entry.get("status") == "INDEXED" and entry.get("version") == digest:
                continue
            if entry.get("status") == "FAILED" and entry.get("version") == digest:
                continue  # terminal failure needs a reviewed new workspace/snapshot
            entry.update(status="PARSING", error=None)
            save_manifest(manifest_path, manifest)
            try:
                parsed = parse_corpus_file(root, relative, path, digest, corpus_id,
                                           config.max_chunk_chars, entry["document_id"])
            except Exception as exc:
                code = str(exc) if str(exc) in {"NO_READABLE_TEXT", "CORPUS_CHANGED_DURING_READ"} else "DOCUMENT_PARSE_OR_CHUNK_FAILED"
                entry.update(status="FAILED", error=code, warnings=[])
                save_manifest(manifest_path, manifest)
                continue

            sources = source_map_entry(parsed)
            if entry.get("source_map") and entry["source_map"] != sources:
                entry.update(status="FAILED", error="SOURCE_MAP_CHANGED_WITHIN_SNAPSHOT")
                save_manifest(manifest_path, manifest)
                continue
            entry.update(status="INDEXING", source_map=sources, chunk_count=len(parsed.chunks),
                         warnings=parsed.warnings, error=None)
            save_manifest(manifest_path, manifest)
            if entry.get("indexed_chunks", 0) > len(parsed.chunks):
                entry.update(status="FAILED", error="MANIFEST_CHUNK_COUNT_MISMATCH")
                save_manifest(manifest_path, manifest)
                continue

            stopped = False
            for start in range(entry.get("indexed_chunks", 0), len(parsed.chunks), batch_size):
                end = min(start + batch_size, len(parsed.chunks))
                try:
                    client.index_batch(parsed.chunks[start:end])
                except RetrievalError as exc:
                    terminal = exc.code in {"INDEX_FAILED", "INDEX_PROVIDER_ACCESS_DENIED"}
                    entry.update(status="FAILED" if terminal else "INTERRUPTED", error=exc.code)
                    save_manifest(manifest_path, manifest)
                    if not terminal:
                        report["fatal_error"] = exc.code
                        stopped = True
                        break
                    stopped = True
                    break
                entry["indexed_chunks"] = end
                save_manifest(manifest_path, manifest)
            if stopped:
                if report["fatal_error"]:
                    break
                continue
            entry.update(status="INDEXED", error=None)
            save_manifest(manifest_path, manifest)

        statuses = [entry["status"] for entry in manifest["files"].values()]
        counts = {status: statuses.count(status) for status in sorted(set(statuses))}
        report["indexed_files"] = counts.get("INDEXED", 0)
        report["file_status_counts"] = counts
        report["indexed_segments"] = sum(entry.get("indexed_chunks", 0)
                                          for entry in manifest["files"].values())
        report["indexed_source_blocks"] = sum(
            len({ref for source in entry.get("source_map", [])[:entry.get("indexed_chunks", 0)]
                 for ref in source.get("source_refs", [])})
            for entry in manifest["files"].values())
        report["ingestion_batches"] = [
            {"track_id": track.get("track_id"), "source_count": len(track.get("sources", [])),
             "status": track.get("phase")}
            for track in client.tracks
        ]
        if binding is not None:
            try:
                require_binding(binding, capture_binding(root, catalog))
            except (OSError, ValueError):
                report["fatal_error"] = "CORPUS_SNAPSHOT_MISMATCH"
        if report["fatal_error"]:
            manifest["state"] = "INTERRUPTED"
        elif counts.get("PENDING", 0) or counts.get("INTERRUPTED", 0) or counts.get("PARSING", 0) or counts.get("INDEXING", 0):
            manifest["state"] = "PARTIAL"
        elif report["indexed_files"] == len(files):
            manifest["state"] = "READY"
        else:
            manifest["state"] = "PARTIAL"
        report["state"] = manifest["state"]
        save_manifest(manifest_path, manifest)

        if query and client.ready and not report["fatal_error"]:
            retrieval = {"query": query, "verified": False, "evidence": [], "issue": None}
            try:
                raw = client.query(query)
                registry = CorpusEvidenceRegistry(root, manifest, client.tracks)
                retrieval["evidence"] = registry.evidence_batch(raw["chunks"])
                retrieval["verified"] = bool(retrieval["evidence"])
                retrieval["distinct_documents"] = len({e["document_id"] for e in retrieval["evidence"]})
                retrieval["distinct_batches"] = len({e["batch_id"] for e in retrieval["evidence"] if e["batch_id"]})
                if not retrieval["verified"]:
                    retrieval["issue"] = "RETRIEVAL_EMPTY_UNCONFIRMED"
            except (RetrievalError, ValueError, OSError) as exc:
                retrieval["issue"] = (exc.code if isinstance(exc, RetrievalError) else
                                       str(exc) if isinstance(exc, ValueError) else "SOURCE_REOPEN_FAILED")
            report["retrieval"] = retrieval
    finally:
        # Closing HTTP leaves the owned-by-operator Compose workspace and data intact.
        client.close()

    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return report


def _git_head(path: Path) -> str | None:
    try:
        result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=path,
                                capture_output=True, timeout=3, check=True, text=True)
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    return value if re.fullmatch(r"[0-9a-f]{40}", value) else None
