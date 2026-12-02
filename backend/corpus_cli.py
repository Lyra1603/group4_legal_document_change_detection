"""Resume-safe CLI for source-traced LightRAG ingestion of a DOCX directory."""
import argparse
import json
from pathlib import Path
import sys

from .app.config import LightRAGConfig
from .app.context.corpus_ingest import run_corpus_ingest
from .app.context.lightrag_client import RetrievalError


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True,
                        help="Thư mục DOCX cần lập chỉ mục (duyệt đệ quy).")
    parser.add_argument("--catalog", type=Path,
                        help="Chỉ nạp DOCX có bản ghi success trong CSV và dùng ID dataset PoCS.")
    parser.add_argument("--manifest", type=Path,
                        help="Manifest tiến độ; mặc định runtime/lightrag/corpus-jobs/<workspace>.json")
    parser.add_argument("--report", type=Path,
                        help="Báo cáo lượt chạy; mặc định cùng thư mục manifest.")
    parser.add_argument("--batch-size", type=int, default=100,
                        help="Số đoạn nguồn tối đa mỗi POST, không vượt POCS_LIGHTRAG_MAX_CHUNKS.")
    parser.add_argument("--budget", type=int, default=86400,
                        help="Ngân sách thời gian cho phiên chạy (30–86400 giây).")
    parser.add_argument("--query", help="Một câu truy vấn kiểm chứng sau khi các batch đã kết thúc.")
    args = parser.parse_args(argv)
    try:
        config = LightRAGConfig.from_env()
    except (KeyError, ValueError):
        print(json.dumps({"state": "FAILED", "error": "LIGHTRAG_CONFIG_INVALID"}), file=sys.stderr)
        return 2
    manifest = args.manifest or Path("runtime/lightrag/corpus-jobs") / f"{config.workspace}.json"
    report = args.report or manifest.with_name(manifest.stem + "-run.json")
    try:
        result = run_corpus_ingest(args.root, manifest, report, config,
                                   batch_size=args.batch_size,
                                   deadline_seconds=args.budget, query=args.query, catalog=args.catalog)
    except (OSError, ValueError, RetrievalError) as exc:
        code = exc.code if isinstance(exc, RetrievalError) else str(exc)
        print(json.dumps({"state": "FAILED", "error": code}, ensure_ascii=True), file=sys.stderr)
        return 1
    print(json.dumps({key: result.get(key) for key in (
        "snapshot_id", "total_files", "indexed_files", "indexed_segments",
        "indexed_source_blocks", "state",
        "file_status_counts", "fatal_error", "retrieval")}, ensure_ascii=True))
    return 0 if result.get("file_status_counts", {}).get("INDEXED") == result["total_files"] and not result.get("fatal_error") and (not args.query or (result.get("retrieval") or {}).get("verified")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
