"""Shared study I/O. Keep CSV schema checks and audit decisions in each caller."""
import csv
from contextlib import contextmanager
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.corpus.naming import parse_dataset_id


@contextmanager
def csv_reader(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        yield csv.DictReader(stream)


def iter_csv(path):
    with csv_reader(path) as reader:
        yield from reader


def csv_table(path):
    with csv_reader(path) as reader:
        return reader.fieldnames, list(reader)


def read_csv(path):
    return csv_table(path)[1]


def indexed_csv(path):
    return {row["id"]: row for row in read_csv(path)}


def optional_csv(path):
    """The catalog and PDF fallback allow absent files and normalize missing cells."""
    if not path.is_file():
        return []
    return [{str(k): "" if v is None else str(v) for k, v in row.items() if k is not None}
            for row in read_csv(path)]


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def native_path(path):
    path = Path(path)
    if os.name == "nt":
        absolute = os.path.abspath(path)
        prefix = "\\\\?\\"
        if not absolute.startswith(prefix):
            absolute = (prefix + "UNC\\" + absolute[2:]
                        if absolute.startswith("\\\\") else prefix + absolute)
        path = Path(absolute)
    return path


def sha256_file(path):
    path = native_path(path)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def compact(text, *, remove=False):
    if remove:
        return re.sub(r"[\s\u200b\ufeff]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def extract(data, *, legacy_runs=False, paragraphs=False):
    """Return text, table count (paragraph count in legacy audits) and any LFS issue."""
    if data.startswith(b"version https://git-lfs.github.com/spec/"):
        return "", 0, "LFS_POINTER"
    from lxml import etree
    with zipfile.ZipFile(BytesIO(data)) as archive:
        xml = etree.fromstring(archive.read("word/document.xml"),
                               etree.XMLParser(resolve_entities=False, no_network=True))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    if legacy_runs:
        return " ".join(" ".join(n.itertext()) for n in xml.iter(w+"t")), 0, ""
    body = xml if paragraphs else xml.find(w+"body")
    if body is None:
        raise ValueError("no body")
    ns = "{*}" if paragraphs else w
    lines = ["".join(t.text or "" for t in p.iter(ns+"t")).strip() for p in body.iter(ns+"p")]
    lines = list(filter(None, lines))
    return "\n".join(lines), len(lines) if paragraphs else sum(1 for _ in body.iter(w+"tbl")), ""


def docx_text(path, *, legacy_runs=False):
    text, count, issue = extract(Path(path).read_bytes(), paragraphs=True, legacy_runs=legacy_runs)
    if issue:
        raise zipfile.BadZipFile("File is not a zip file")
    return text, count
