"""Portable byte snapshot of the complete DOCX inventory and its CSV catalogue.

A matching snapshot does not establish legal validity or chronological version.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
from stat import FILE_ATTRIBUTE_REPARSE_POINT, S_ISREG
from tempfile import NamedTemporaryFile
from threading import Lock

FORMAT = "pocs-corpus-binding-v1"


def file_hash(path):
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _signature(info):
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino, info.st_dev


def _digest(path, cache, *, initial=None):
    signature = _signature(initial if initial is not None else path.stat())
    previous = cache.get(path) if cache is not None else None
    digest = previous[1] if previous and previous[0] == signature else file_hash(path)
    after = path.lstat() if initial is not None else path.stat()
    if signature != _signature(after):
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
        # A regular file directly under the resolved root has no intermediate
        # directories to resolve. Still recheck its identity on every request.
        if path.parent == corpus:
            info = path.lstat()
            if S_ISREG(info.st_mode) and not getattr(info, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT:
                previous = _cache.get(path) if _cache is not None else None
                if previous and _signature(info) == previous[0]:
                    digest = previous[1]
                else:
                    digest = _digest(path, _cache, initial=info)
                files.append(dict(path=path.name, sha256=digest))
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
    """Recheck inventory/stat each request and reuse digests for unchanged files.

    Fresh offline/build/ingest checks never use this cache. It assumes a normal
    local filesystem, not adversarial edits preserving all stat fields.
    """
    def __init__(self):
        self._cache = {}
        self._lock = Lock()

    def restore(self, directory, cache_path):
        """Import local DOCX digests only. Every hit still requires a matching stat."""
        try:
            root = directory.resolve(strict=True)
            checksum, payload = cache_path.read_bytes().split(b'\n', 1)
            if sha256(payload).hexdigest().encode() != checksum:
                return
            data = json.loads(payload)
            if data['version'] != 1 or data['root'] != str(root):
                return
            restored = {}
            for name, signature, digest in data['files']:
                if (Path(name).name != name or not name.lower().endswith('.docx')
                        or len(signature) != 5 or not all(type(n) is int for n in signature)
                        or not isinstance(digest, str) or len(digest) != 64
                        or bytes.fromhex(digest).hex() != digest):
                    return
                restored[root / name] = (tuple(signature), digest)
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            return
        with self._lock:
            for path, entry in restored.items():
                self._cache.setdefault(path, entry)

    def save(self, directory, cache_path):
        root = directory.resolve(strict=True)
        with self._lock:
            files = [(path.name, signature, digest) for path, (signature, digest) in self._cache.items()
                     if path.parent == root and path.suffix.lower() == '.docx']
        payload = json.dumps(dict(version=1, root=str(root), files=files)).encode()
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(dir=cache_path.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write(sha256(payload).hexdigest().encode() + b'\n' + payload)
            os.replace(temp, cache_path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def digest(self, path):
        with self._lock:
            previous = self._cache.get(path)
            if previous and previous[0] == _signature(path.stat()):
                return previous[1]
            return _digest(path, self._cache)

    def current(self, corpus, catalog):
        with self._lock:
            return capture_binding(corpus, catalog, _cache=self._cache)
