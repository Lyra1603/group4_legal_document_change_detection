"""Portable byte snapshot of the complete DOCX inventory and its CSV catalogue.

A matching snapshot does not establish legal validity or chronological version.
"""
from hashlib import sha256
import json
from pathlib import Path
from threading import Lock

FORMAT = "pocs-corpus-binding-v1"


def file_hash(path):
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _digest(path, cache):
    before = path.stat()
    signature = (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_ino)
    previous = cache.get(path) if cache is not None else None
    digest = previous[1] if previous and previous[0] == signature else file_hash(path)
    after = path.stat()
    if signature != (after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_ino):
        raise ValueError("CORPUS_CHANGED_DURING_READ")
    if cache is not None:
        cache[path] = (signature, digest)
    return digest


def capture_binding(corpus, catalog, *, _cache=None):
    corpus = Path(corpus).resolve(strict=True)
    catalog = Path(catalog).resolve(strict=True)
    if not corpus.is_dir() or not catalog.is_file():
        raise ValueError("CORPUS_BINDING_SOURCE_INVALID")
    files = []
    for path in corpus.rglob("*"):
        if path.suffix.lower() != ".docx":
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(corpus):
            raise ValueError("CORPUS_BINDING_UNSAFE_PATH")
        if path.is_file():
            digest = _digest(path, _cache)
            files.append(dict(path=path.relative_to(corpus).as_posix(), sha256=digest))
    files.sort(key=lambda item: item["path"])
    payload = dict(format=FORMAT, catalog_sha256=_digest(catalog, _cache), files=files)
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {**payload, "snapshot_id": sha256(encoded.encode("utf-8")).hexdigest()}


def require_binding(expected, current):
    if not isinstance(expected, dict) or expected.get("format") != FORMAT:
        raise ValueError("CORPUS_BINDING_REQUIRED")
    if expected != current:
        raise ValueError("CORPUS_SNAPSHOT_MISMATCH")


def verify_manifest_binding(manifest, current, files, document_ids):
    if (not isinstance(manifest, dict) or not isinstance(manifest.get("files"), dict)
            or any(not isinstance(entry, dict) for entry in manifest["files"].values())):
        raise ValueError("CORPUS_INDEX_SCOPE_MISMATCH")
    require_binding(manifest.get("corpus_binding"), current)
    expected = {relative: (digest, document_ids[relative])
                for relative, _, digest in files if relative in document_ids}
    actual = {relative: (entry.get("version"), entry.get("document_id"))
              for relative, entry in manifest["files"].items()}
    if not expected or actual != expected:
        raise ValueError("CORPUS_INDEX_SCOPE_MISMATCH")


class BindingVerifier:
    """Recheck inventory/stat each request; hash unchanged files once per process.

    Fresh offline/build/ingest checks never use this cache. It assumes a normal
    local filesystem, not adversarial edits preserving all stat fields.
    """
    def __init__(self):
        self._cache = {}
        self._lock = Lock()

    def current(self, corpus, catalog):
        with self._lock:
            return capture_binding(corpus, catalog, _cache=self._cache)
