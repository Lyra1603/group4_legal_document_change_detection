"""Cache content.parquet tu Hugging Face (co kiem tra SHA-256) va doc theo ID bang pyarrow."""
from __future__ import annotations

import argparse
from collections.abc import Iterable
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import urllib.error
import urllib.request

DATASET = "th1nhng0/vietnamese-legal-documents"
REVISION = "8977887f17be2defae4c5171d55562e1cde7d695"
PARQUET_REL_PATH = "data/content.parquet"
PARQUET_FILENAME = "content.parquet"
META_FILENAME = "content.parquet.meta.json"
REQUIRED_COLUMNS = ("id", "content_html")
DEFAULT_CACHE_ROOT = Path.home() / ".cache" / "pocs" / "hf"
_HEX64 = re.compile(r"[0-9a-fA-F]{64}\Z")
_CHUNK_SIZE = 1024 * 1024


class CacheError(RuntimeError):
    """Loi chung khi lam viec voi cache parquet."""


class CacheNotFoundError(CacheError, FileNotFoundError):
    """Chua co file cache content.parquet."""


class CacheIntegrityError(CacheError, ValueError):
    """Cache bi hong, thieu metadata, sai revision hoac sai SHA-256."""


def resolve_revision(revision: str | None = None) -> str:
    rev = (revision or REVISION).strip()
    if len(rev) >= 7 and REVISION.startswith(rev):
        return REVISION
    return rev


def resolve_cache_dir(cache_dir: str | Path | None = None, revision: str | None = None) -> Path:
    rev = resolve_revision(revision)
    if cache_dir is not None:
        return Path(cache_dir).expanduser().resolve()
    return (DEFAULT_CACHE_ROOT / rev).resolve()


def source_url(revision: str | None = None) -> str:
    rev = resolve_revision(revision)
    return f"https://huggingface.co/datasets/{DATASET}/resolve/{rev}/{PARQUET_REL_PATH}"


def hash_html(content: str | None) -> str:
    raw = ("" if content is None else str(content)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(_CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_hex64(value: str | None, label: str = "SHA-256") -> str | None:
    if value is None or value == "":
        return None
    text = str(value).strip().lower()
    if not _HEX64.fullmatch(text):
        raise ValueError(f"{label} phai du 64 ky tu hex: {value!r}")
    return text


def _load_pyarrow():
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as error:
        raise CacheError(
            "Thieu thu vien pyarrow. Hay cai dat: pip install -r requirements.txt"
        ) from error
    return pa, pq


def _validate_parquet_schema(parquet_path: Path) -> tuple[int, object]:
    _, pq = _load_pyarrow()
    try:
        pf = pq.ParquetFile(parquet_path)
        names = set(pf.schema_arrow.names)
        missing = [col for col in REQUIRED_COLUMNS if col not in names]
        if missing:
            raise CacheIntegrityError(
                f"Parquet thieu cot bat buoc {missing}: {parquet_path}"
            )
        num_rows = int(pf.metadata.num_rows) if pf.metadata is not None else 0
        id_type = pf.schema_arrow.field("id").type
        return num_rows, id_type
    except CacheIntegrityError:
        raise
    except Exception as error:
        raise CacheIntegrityError(
            f"File parquet bi hong hoac khong doc duoc ({parquet_path}): {type(error).__name__}: {error}"
        ) from error


def _write_json_atomic(path: Path, payload: dict) -> None:
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=".meta_",
            suffix=".tmp",
            mode="w",
            encoding="utf-8",
            delete=False,
        ) as handle:
            tmp_path = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def verify_cache(
    cache_dir: str | Path | None = None,
    *,
    revision: str | None = None,
    expected_sha256: str | None = None,
) -> dict:
    rev = resolve_revision(revision)
    cdir = resolve_cache_dir(cache_dir, rev)
    expected = _normalize_hex64(expected_sha256, "expected_sha256")
    parquet_path = cdir / PARQUET_FILENAME
    meta_path = cdir / META_FILENAME

    if not parquet_path.is_file():
        raise CacheNotFoundError(
            f"Chua co cache parquet tai {parquet_path}. "
            f"Chay: python data/legal-dataset-study/source_cache.py download --cache-dir \"{cdir}\""
        )

    meta = None
    if meta_path.is_file():
        try:
            loaded = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise CacheIntegrityError(
                f"Khong doc duoc metadata cache {meta_path}: {error}"
            ) from error
        if not isinstance(loaded, dict):
            raise CacheIntegrityError(f"Metadata cache phai la JSON object: {meta_path}")
        meta = loaded
        if meta.get("dataset") != DATASET:
            raise CacheIntegrityError(
                f"Cache khac dataset: {meta.get('dataset')!r} != {DATASET!r}"
            )
        if resolve_revision(meta.get("revision")) != rev:
            raise CacheIntegrityError(
                f"Cache khac revision: {meta.get('revision')!r} != {rev!r}"
            )
        meta_sha = _normalize_hex64(meta.get("sha256"), "meta.sha256")
        if meta_sha is None:
            raise CacheIntegrityError(f"Metadata cache thieu sha256 hop le: {meta_path}")
    elif expected is None:
        raise CacheIntegrityError(
            f"Thieu file metadata {meta_path} va khong truyen --expected-sha256."
        )
    else:
        meta_sha = None

    actual_size = parquet_path.stat().st_size
    if meta is not None and meta.get("size_bytes") is not None:
        if int(meta["size_bytes"]) != actual_size:
            raise CacheIntegrityError(
                f"Kich thuoc parquet khong khop metadata: {actual_size} != {meta['size_bytes']}"
            )

    actual_sha = sha256_file(parquet_path)
    if meta_sha is not None and actual_sha != meta_sha:
        raise CacheIntegrityError(
            f"SHA-256 parquet khong khop metadata: {actual_sha} != {meta_sha}"
        )
    if expected is not None and actual_sha != expected:
        raise CacheIntegrityError(
            f"SHA-256 parquet khong khop expected_sha256: {actual_sha} != {expected}"
        )

    num_rows, _ = _validate_parquet_schema(parquet_path)
    return {
        "verified": True,
        "dataset": DATASET,
        "revision": rev,
        "cache_dir": str(cdir),
        "parquet_path": str(parquet_path),
        "meta_path": str(meta_path) if meta_path.is_file() else None,
        "sha256": actual_sha,
        "size_bytes": actual_size,
        "num_rows": num_rows,
        "source_url": (meta or {}).get("source_url") or source_url(rev),
        "downloaded_at": (meta or {}).get("downloaded_at"),
    }


def download_cache(
    cache_dir: str | Path | None = None,
    *,
    revision: str | None = None,
    expected_sha256: str | None = None,
    force: bool = False,
    timeout: int = 120,
    opener=None,
) -> dict:
    rev = resolve_revision(revision)
    cdir = resolve_cache_dir(cache_dir, rev)
    expected = _normalize_hex64(expected_sha256, "expected_sha256")
    if not force:
        try:
            existing = verify_cache(cdir, revision=rev, expected_sha256=expected)
            existing["reused"] = True
            return existing
        except CacheNotFoundError:
            pass

    cdir.mkdir(parents=True, exist_ok=True)
    url = source_url(rev)
    headers = {"User-Agent": "pocs-source-cache/1.0"}
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    request = urllib.request.Request(url, headers=headers)
    open_fn = opener or urllib.request.urlopen

    parquet_path = cdir / PARQUET_FILENAME
    meta_path = cdir / META_FILENAME
    tmp_path = None
    digest = hashlib.sha256()
    bytes_written = 0
    content_length = None
    linked_sha256 = None
    etag = None

    try:
        with open_fn(request, timeout=timeout) as response:
            resp_headers = getattr(response, "headers", None) or {}
            raw_len = resp_headers.get("Content-Length")
            if raw_len and str(raw_len).strip().isdigit():
                content_length = int(str(raw_len).strip())
            etag = resp_headers.get("ETag")
            raw_linked = resp_headers.get("X-Linked-ETag")
            if raw_linked:
                candidate = str(raw_linked).strip().strip('"').lower()
                if _HEX64.fullmatch(candidate):
                    linked_sha256 = candidate

            with tempfile.NamedTemporaryFile(
                dir=cdir,
                prefix=".content_",
                suffix=".parquet.tmp",
                mode="wb",
                delete=False,
            ) as handle:
                tmp_path = Path(handle.name)
                while True:
                    chunk = response.read(_CHUNK_SIZE)
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
                    bytes_written += len(chunk)
                handle.flush()
                os.fsync(handle.fileno())
    except urllib.error.HTTPError as error:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise CacheError(f"Tai parquet that bai (HTTP {error.code}): {url}") from error
    except Exception:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        raise

    try:
        if content_length is not None and bytes_written != content_length:
            raise CacheIntegrityError(
                f"Tai thieu du lieu parquet: {bytes_written} != {content_length} bytes"
            )
        actual_sha = digest.hexdigest()
        if linked_sha256 is not None and actual_sha != linked_sha256:
            raise CacheIntegrityError(
                f"SHA-256 parquet khong khop X-Linked-ETag: {actual_sha} != {linked_sha256}"
            )
        if expected is not None and actual_sha != expected:
            raise CacheIntegrityError(
                f"SHA-256 parquet khong khop expected_sha256: {actual_sha} != {expected}"
            )
        num_rows, _ = _validate_parquet_schema(tmp_path)
        meta = {
            "dataset": DATASET,
            "revision": rev,
            "config": "content",
            "split": "data",
            "parquet_file": PARQUET_REL_PATH,
            "source_url": url,
            "downloaded_at": datetime.now(timezone.utc).isoformat(),
            "size_bytes": bytes_written,
            "num_rows": num_rows,
            "sha256": actual_sha,
            "etag": etag,
            "x_linked_etag": linked_sha256,
        }
        os.replace(tmp_path, parquet_path)
        tmp_path = None
        _write_json_atomic(meta_path, meta)
        return {
            **meta,
            "verified": True,
            "reused": False,
            "cache_dir": str(cdir),
            "parquet_path": str(parquet_path),
            "meta_path": str(meta_path),
        }
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


class SourceCache:
    """Doc HTML va hash HTML theo ID tu content.parquet da xac minh."""

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        *,
        revision: str | None = None,
        expected_sha256: str | None = None,
    ):
        self.meta = verify_cache(
            cache_dir, revision=revision, expected_sha256=expected_sha256
        )
        self.dataset = self.meta["dataset"]
        self.revision = self.meta["revision"]
        self.parquet_path = Path(self.meta["parquet_path"])
        self.parquet_sha256 = self.meta["sha256"]
        pa, pq = _load_pyarrow()
        self._pa = pa
        self._pq = pq
        self._id_type = pq.ParquetFile(self.parquet_path).schema_arrow.field("id").type

    def _coerce_id(self, doc_id: str):
        text = str(doc_id)
        if self._pa.types.is_integer(self._id_type):
            return int(text) if re.fullmatch(r"\d+", text) else None
        return text

    def _record_from_pair(self, raw_id, raw_html) -> dict:
        doc_id = str(raw_id)
        html = "" if raw_html is None else str(raw_html)
        return {
            "id": doc_id,
            "content_html": html,
            "source_html_sha256": hash_html(html),
            "dataset": self.dataset,
            "revision": self.revision,
            "parquet_sha256": self.parquet_sha256,
        }

    def get_content(self, doc_id: str) -> dict | None:
        key = self._coerce_id(doc_id)
        if key is None:
            return None
        table = self._pq.read_table(
            self.parquet_path,
            columns=list(REQUIRED_COLUMNS),
            filters=[("id", "=", key)],
        )
        data = table.to_pydict()
        ids = data.get("id", [])
        htmls = data.get("content_html", [])
        if not ids:
            return None
        first_record = self._record_from_pair(ids[0], htmls[0])
        for extra_id, extra_html in zip(ids[1:], htmls[1:]):
            if hash_html(extra_html) != first_record["source_html_sha256"]:
                raise CacheIntegrityError(
                    f"Phat hien ID trung lap khac noi dung HTML trong cache: {extra_id!r}"
                )
        return first_record

    def iter_contents(self, doc_ids: Iterable[str], chunk_size: int = 256):
        ordered = list(dict.fromkeys(str(i) for i in doc_ids))
        for start in range(0, len(ordered), chunk_size):
            batch = ordered[start : start + chunk_size]
            keys = [k for k in (self._coerce_id(i) for i in batch) if k is not None]
            if not keys:
                continue
            table = self._pq.read_table(
                self.parquet_path,
                columns=list(REQUIRED_COLUMNS),
                filters=[("id", "in", keys)],
            )
            data = table.to_pydict()
            seen: dict[str, dict] = {}
            for raw_id, raw_html in zip(data.get("id", []), data.get("content_html", [])):
                rec = self._record_from_pair(raw_id, raw_html)
                if rec["id"] in seen:
                    if seen[rec["id"]]["source_html_sha256"] != rec["source_html_sha256"]:
                        raise CacheIntegrityError(
                            f"Phat hien ID trung lap khac noi dung HTML trong cache: {rec['id']!r}"
                        )
                    continue
                seen[rec["id"]] = rec
            for requested_id in batch:
                if requested_id in seen:
                    yield seen[requested_id]


def get_content(
    doc_id: str,
    *,
    cache_dir: str | Path | None = None,
    revision: str | None = None,
    expected_sha256: str | None = None,
) -> dict | None:
    cache = SourceCache(
        cache_dir, revision=revision, expected_sha256=expected_sha256
    )
    return cache.get_content(doc_id)


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_dl = sub.add_parser("download", help="Tai va xac minh content.parquet vao thu muc cache.")
    p_dl.add_argument("--cache-dir", type=Path, default=None)
    p_dl.add_argument("--revision", default=REVISION)
    p_dl.add_argument("--expected-sha256", default=None)
    p_dl.add_argument("--force", action="store_true")

    p_vf = sub.add_parser("verify", help="Kiem tra tinh toan ven cua cache parquet hien co.")
    p_vf.add_argument("--cache-dir", type=Path, default=None)
    p_vf.add_argument("--revision", default=REVISION)
    p_vf.add_argument("--expected-sha256", default=None)

    p_get = sub.add_parser("get", help="Lay HTML va hash HTML cua mot ID tu cache.")
    p_get.add_argument("id")
    p_get.add_argument("--cache-dir", type=Path, default=None)
    p_get.add_argument("--revision", default=REVISION)
    p_get.add_argument("--expected-sha256", default=None)
    p_get.add_argument("--show-html", action="store_true")
    p_get.add_argument("--output", type=Path, default=None)

    args = parser.parse_args()
    try:
        if args.command == "download":
            info = download_cache(
                args.cache_dir,
                revision=args.revision,
                expected_sha256=args.expected_sha256,
                force=args.force,
            )
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
        if args.command == "verify":
            info = verify_cache(
                args.cache_dir,
                revision=args.revision,
                expected_sha256=args.expected_sha256,
            )
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
        rec = get_content(
            args.id,
            cache_dir=args.cache_dir,
            revision=args.revision,
            expected_sha256=args.expected_sha256,
        )
        if rec is None:
            print(json.dumps({"id": args.id, "found": False}, ensure_ascii=False))
            return 1
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rec["content_html"], encoding="utf-8")
        summary = {
            "id": rec["id"],
            "found": True,
            "source_html_sha256": rec["source_html_sha256"],
            "html_chars": len(rec["content_html"]),
            "parquet_sha256": rec["parquet_sha256"],
            "revision": rec["revision"],
        }
        if args.show_html:
            summary["content_html"] = rec["content_html"]
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    except (CacheError, OSError, ValueError) as error:
        parser.exit(2, f"That bai: {error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
