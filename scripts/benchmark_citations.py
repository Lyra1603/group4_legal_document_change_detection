"""Measure literal citation localization offline with python -m scripts.benchmark_citations.

Each hit simulates retrieval of a known, unique Reader block from a packed
record. This measures attribution only. No model or ranking is evaluated.
"""
import argparse
import json
from pathlib import Path

from backend.app.context.chunk_builder import build_chunks, pack_adjacent_chunks
from backend.app.context.source_registry import SourceRegistry
from backend.app.document_processing.parser.legal_structure_parser import parse_docx


def benchmark(root: Path, max_chars: int) -> dict:
    paths = sorted(root.rglob("*.docx"))
    if not paths or max_chars <= 0:
        raise ValueError("Provide a directory of DOCX files and a positive chunk size")
    scores = dict(documents=len(paths), max_chars=max_chars, oversized_documents=0,
                  eligible=0, exact_locators=0, rejected=0, spurious_refs=0,
                  whole_chunk_spurious_refs=0)
    for path in paths:
        parsed = parse_docx(path, document_id="test")
        blocks = [dict(source_ref=b["source_ref"], text=b["text"]) for b in parsed["source_blocks"]]
        doc = dict(document_id="test", role="REFERENCE", filename=path.name, file_type="DOCX", blocks=blocks)
        longest = max(len(b["text"]) for b in blocks)
        scores["oversized_documents"] += int(longest > max_chars)
        chunks = build_chunks("benchmark", [doc], {"test": "v"}, max_chunks=len(blocks), max_chars=longest)
        packed = pack_adjacent_chunks(chunks, max_chars)
        registry = SourceRegistry(packed, [doc])
        lookup = {b["source_ref"]: b["text"] for b in blocks}
        for chunk in packed:
            if len(chunk.source_refs) < 2:
                continue
            for ref in chunk.source_refs:
                quote = lookup[ref].strip()
                if len(quote) < 25 or chunk.text.find(quote) != chunk.text.rfind(quote):
                    continue
                scores["eligible"] += 1
                scores["whole_chunk_spurious_refs"] += len(chunk.source_refs) - 1
                try:
                    hit = registry.evidence(dict(file_path=chunk.file_source, content=quote))
                except ValueError:
                    scores["rejected"] += 1
                    continue
                scores["exact_locators"] += int(hit["source_refs"] == [ref] and hit["quote"] == quote)
                scores["spurious_refs"] += len(set(hit["source_refs"]) - {ref})
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/raw"))
    parser.add_argument("--max-chars", type=int, default=2500)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.root, args.max_chars), indent=2))
