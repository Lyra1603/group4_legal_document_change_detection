"""Offline, bounded evaluation. No server or corpus ingestion."""
import gzip
import hashlib
import json
from pathlib import Path
from collections import Counter, defaultdict

from .app.context.civil_scope import annotate
from .app.context.civil_vectors import VectorCache, fingerprint, PROFILE
from .app.context.owned_server import read_provider_env
from .app.context.civil_dependencies import signals

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/"runtime/sd-embedding-pilot"
AUDIT = ROOT/"runtime/sd-audit-02"
GRAPH = ROOT/"runtime/integrated-check-57/document-graph.json"
FIXTURE = ROOT/"test/context_suite/civil_scope_cases.json"
CORPUS = ROOT/"data/legal-dataset-study/data/lightrag"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")


def select():
    docs = read(AUDIT/"documents.json")
    fixture = read(FIXTURE)
    controls = set(fixture["sources"])
    pairs = [json.loads(line) for line in (ROOT/"runtime/sd-replay-02/decisions.jsonl").read_text(encoding="utf8").splitlines()]
    ids = {r[k] for r in pairs for k in ("source","target")}
    if len(ids)!=831 or len(pairs)!=1780 or len(controls)!=71:
        raise ValueError("UNEXPECTED_BASELINE")
    targets = ids | controls
    excluded = {k.split(":block:")[0] for k in targets}
    counts = Counter()
    with gzip.open(AUDIT/"atoms.jsonl.gz","rt",encoding="utf8") as stream:
        for line in stream:
            counts[json.loads(line)["document_id"]] += 1
    # Deterministic, disjoint sample of small documents; do not index the full corpus.
    eligible = [k for k,n in counts.items() if 8<=n<=22 and k not in excluded and k.startswith("dataset:")]
    extra = set(sorted(eligible,key=lambda x:hashlib.sha256(x.encode()).digest())[:50])
    if len(extra)!=50:
        raise ValueError("INSUFFICIENT_SAMPLE")
    records = {}
    with gzip.open(AUDIT/"atoms.jsonl.gz","rt",encoding="utf8") as stream:
        for line in stream:
            a = json.loads(line)
            if a["id"] in targets or a["document_id"] in extra:
                meta = docs[a["document_id"]]
                if meta["version"] != a["version"]:
                    raise ValueError("VERSION_MISMATCH")
                records[a["id"]] = annotate(a,meta)
    for k,v in fixture["sources"].items():
        if records[k]["quote"] != v["quote"] or records[k]["version"] != v["version"]:
            raise ValueError("CONTROL_SOURCE_MISMATCH")
    if not targets.issubset(records) or len(records)>2050:
        raise ValueError("SAMPLE_SIZE_MISMATCH")
    selected = {a["document_id"]:docs[a["document_id"]] for a in records.values()}
    from .civil_semantic_cli import filesystem_path
    for meta in selected.values():
        path = filesystem_path(CORPUS/meta["path"])
        if path.parent != filesystem_path(CORPUS) or hashlib.sha256(path.read_bytes()).hexdigest()!=meta["version"]:
            raise ValueError("SOURCE_MISMATCH")
    noise = sorted(ids-controls,key=lambda k:hashlib.sha256(k.encode()).digest())[:100]
    stages = {"2A":sorted(controls | set(noise)), "2B":sorted(targets), "2C":sorted(records)}
    return records,selected,stages,pairs,fixture["cases"]


def inputs(a):
    attrs = [item["raw"] for item in a["concepts"]]
    attrs.extend(v["raw"] for k,v in a["fields"].items() if k in
                 {"actor","activity","object","legal_event","modality","condition","legal_consequence"})
    attrs.extend(q["value"]["raw"]+" "+q["unit"]["raw"] for q in a["quantities"])
    parts = list(dict.fromkeys(attrs))
    return a["quote"][:2600], " · ".join(parts)[:1000] if len(parts)>1 else ""


def prepare():
    records,docs,stages,pairs,cases = select()
    OUT.mkdir(parents=True,exist_ok=True)
    snap = read(AUDIT/"summary.json")["snapshot"]
    if read(GRAPH)["corpus_binding"]["snapshot_id"] != snap:
        raise ValueError("GRAPH_SNAPSHOT_MISMATCH")
    write(OUT/"sample.json",dict(records=records,docs=docs,stages=stages,pairs=pairs,cases=cases,snapshot=snap))
    print({k:len(v) for k,v in stages.items()},len(docs),flush=True)


def vectors(data, cache, stage):
    keys = data["stages"][stage]
    docs = data["docs"]
    atoms = [data["records"][k] for k in keys]
    doc_keys = sorted({a["document_id"] for a in atoms})
    titles = [" · ".join(filter(None,(docs[k]["title"],docs[k]["legal_domain"],docs[k]["document_type"])))[:1000] for k in doc_keys]
    provisions,attributes = zip(*(inputs(a) for a in atoms))
    idx = [i for i,t in enumerate(attributes) if t]
    texts = list(provisions)+[attributes[i] for i in idx]+titles
    manifest = dict(profile=PROFILE,snapshot=data["snapshot"],documents=dict(zip(doc_keys,map(fingerprint,titles))),
                    atoms={k:dict(version=a["version"],text=fingerprint(t),attributes=fingerprint(s) if s else None,
                                  truncated=len(a["quote"])>2600) for k,a,t,s in zip(keys,atoms,provisions,attributes)})
    write(OUT/(stage+"-manifest.json"),manifest)
    matrix = cache.vectors(texts,stage)
    return matrix,idx,doc_keys


def evaluate(data, cache, stage):
    import time
    from .app.context.civil_rank import rank_all
    from .app.context.civil_dependencies import assess
    start=time.monotonic()
    keys = data["stages"][stage]
    records = data["records"]
    graph = read(GRAPH)
    if graph["corpus_binding"]["snapshot_id"] != data["snapshot"]:
        raise ValueError("GRAPH_MISMATCH")  # before vectors(): no paid embedding call for a rejected run
    matrix,idx,doc_keys = vectors(data,cache,stage)
    rows = list(rank_all([records[k] for k in keys],matrix,idx,doc_keys,graph["edges"]))
    lookup = {}
    with (OUT/(stage+"-rankings.jsonl")).open("w",encoding="utf8") as stream:
        for row in rows:
            stream.write(json.dumps(row,ensure_ascii=False)+"\n")
            lookup[row["source"]] = dict(bm25=row["baseline"],vector=row["vector_only"],
                                         hybrid=[v["target"] for v in row["candidates"]])
    def positions(a,b):
        return {k:(v.index(b)+1 if b in v else None) for k,v in lookup[a].items()}
    previous = OUT/(stage+"-rrf-v1.json")
    if previous.exists():
        for key,items in read(previous).items():
            lookup[key]["initial_rrf"] = items
    checks=[]
    for c in data["cases"]:
        a,b=c["source"],c["target"]
        rules = [m["rule"] for m in assess(records[a],records[b])["matches"]]
        checks.append(dict(case=c["case"],source=a,target=b,forward=positions(a,b),reverse=positions(b,a),
                           expected=c["expected"],rules=rules))
    assert all(r["rules"]==r["expected"] for r in checks)
    metrics={}
    for method in lookup[keys[0]]:
        ranks = [r["forward"][method] or 100000 for r in checks[43:]]
        metrics[method] = dict(hits10=sum(x<=10 for x in ranks),hits20=sum(x<=20 for x in ranks),
                               mrr20=round(sum(1/x for x in ranks if x<=20)/len(ranks),4),
                               rejected_sample_in20=sum((r["forward"][method] or 999)<=20 for r in checks[:43] if not r["expected"]))
    replay=Counter()
    if stage!="2A":
        for d in data["pairs"]:
            for method,pos in positions(d["source"],d["target"]).items():
                if pos and pos<=20:
                    replay[method]+=1
                    replay[method+"_"+d["status"]]+=1
    remaining = Counter()
    with (OUT/(stage+"-screened.jsonl")).open("w",encoding="utf8") as stream:
        for row in rows:
            for pos,entry in enumerate(row["candidates"]+row["strong_extra"],1):
                decision = assess(records[row["source"]],records[entry["target"]])
                if decision["matches"]:
                    remaining["top30" if pos<=len(row["candidates"]) else "extra"]+=1
                    if pos<=20 and pos<=len(row["candidates"]):
                        remaining["top20"]+=1
                    stream.write(json.dumps(decision,ensure_ascii=False)+"\n")
    totals=Counter(records[k]["document_id"] for k in keys)
    candidates=sum(len(r["candidates"]) for r in rows)
    extra=sum(len(r["strong_extra"]) for r in rows)
    unique=len({fingerprint(t) for k in keys for t in inputs(records[k]) if t})
    result=dict(stage=stage,documents=len(doc_keys),atoms=len(keys),attr_vectors=len(idx),
                logical_vectors=len(matrix),unique_non_doc_inputs=unique,
                allowed_pairs=len(keys)**2-sum(x*x for x in totals.values()),
                candidates=candidates,strong_extra=extra,after_sd=remaining,metrics=metrics,
                old_directions_in20=replay,positive_ranks=[c["forward"] for c in checks[43:]],
                seconds=round(time.monotonic()-start,2),provider=cache.usage().get(stage,{}))
    write(OUT/(stage+"-checks.json"),checks)
    write(OUT/(stage+"-results.json"),result)
    print(json.dumps(result),flush=True)
    return result


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["prepare","2A","2B","2C"])
    parser.add_argument("--live",action="store_true",help="Allow missing Jina vectors to be fetched")
    args = parser.parse_args()
    if args.stage=="prepare":
        prepare()
    else:
        settings = read_provider_env(ROOT/"deploy/lightrag/.env.llm") if args.live else {}
        cache = VectorCache(OUT,settings)
        try:
            evaluate(read(OUT/"sample.json"),cache,args.stage)
        finally:
            cache.close()
