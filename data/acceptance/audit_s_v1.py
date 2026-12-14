"""Run real S–V1 acceptance cases against the local catalog without external services."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from fastapi.testclient import TestClient
from backend.shared_demo import create_app

ROOT = Path(__file__).resolve().parents[2]
CORPUS = "data/legal-dataset-study/data/lightrag/"
CASES = (
    ("data/raw/case_10/08_2014_TT-BTP.docx", {"05/2011/TT-BTP", "22/2010/TT-BTP"}),
    (CORPUS + "152_2024_NĐ-CP-171896.docx", {"62/2015/NĐ-CP"}),
    (CORPUS + "01_2017_NĐ-CP-119683.docx", {"43/2014/NĐ-CP", "44/2014/NĐ-CP", "47/2014/NĐ-CP"}),
)
BASES = {
    "05/2011/TT-BTP": ("data/acceptance/official-sources/05_2011_TT-BTP-official-derived.docx",
                       "https://vbpl.vn/botuphap/Pages/vbpq-toanvan.aspx?ItemID=26170"),
    "22/2010/TT-BTP": (CORPUS + "22_2010_TT-BTP-25860.docx",
                       "https://vbpl.vn/TW/Pages/vbpq-toanvan.aspx?ItemID=25860"),
}


def upload(relative):
    path = ROOT / relative
    return path.name, path.read_bytes()


def checked(response):
    response.raise_for_status()
    return response.json()


def run():
    cases, frontier, failures = [], [], []
    with TemporaryDirectory() as runtime, TestClient(create_app(settings={}, runtime=Path(runtime))) as client:
        for source, expected in CASES:
            s = upload(source)
            files = {"doc_s": s}
            report = checked(client.post("/api/demo/analyses", files=files))
            observed = {target["target_id"] for target in report["targets"]}
            if observed != expected:
                failures.append(f"{source}: expected {sorted(expected)}, got {sorted(observed)}")
            record = dict(source=source, sha256=sha256(s[1]).hexdigest(),
                          expected=sorted(expected), observed=sorted(observed), targets=[])
            for target in report["targets"]:
                number = target["target_id"]
                candidates = target["candidates"]
                status = ("NO_CANDIDATE" if not candidates else
                          "MULTIPLE_CANDIDATES" if len(candidates) > 1 else "ONE_CANDIDATE")
                record["targets"].append(dict(number=number, catalog_status=status, candidates=candidates))
                if status != "ONE_CANDIDATE":
                    evidence = target["instructions"][0]
                    frontier.append(dict(source=source, target=number, status=status,
                                         reason=target["selection_reason"],
                                         quote=evidence.get("scope_quote") or evidence["quote"]))
            for issue in report["unresolved_amendments"]:
                if not issue.get("target_id"):
                    frontier.append(dict(source=source, target="", status="UNRESOLVED_INSTRUCTION",
                                         reason=issue["detail"], quote=issue["instruction"]["quote"]))
            if source == CASES[0][0]:
                for entry in record["targets"]:
                    number = entry["number"]
                    if number not in BASES:
                        continue
                    relative, url = BASES[number]
                    base = upload(relative)
                    endpoint = f'/api/demo/analyses/{report["analysis_id"]}/targets/{quote(number, safe="")}'
                    result = checked(client.post(endpoint, files={**files, "doc_v1": base}))
                    compared = next(item for item in result["targets"] if item["target_id"] == number)
                    diff = any(item.get("text_diff") is not None
                               for item in (compared.get("report") or {}).get("results", []))
                    entry["tested_v1"] = dict(path=relative, source_url=url, sha256=sha256(base[1]).hexdigest(),
                                             text_diff=diff, historical_version_verified=False,
                                             error=compared.get("error"))
                    if not diff or compared.get("error"):
                        failures.append(f"{number}: expected a Text Diff, got {compared.get('error')}")
            cases.append(record)
    return cases, frontier, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    cases, frontier, failures = run()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    result = dict(cases=cases, frontier_rows=len(frontier), failures=failures)
    (args.output_dir / "s-v1-catalog.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with (args.output_dir / "s-v1-frontier.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["source", "target", "status", "reason", "quote"])
        writer.writeheader()
        writer.writerows(frontier)
    print(f"{len(cases)} cases, {len(frontier)} frontier rows, {len(failures)} failures")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
