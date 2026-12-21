"""Five retrieval channels. Scores are retrieval priorities, never legal decisions."""
from collections import Counter, defaultdict
import math
import re

from .civil_dependencies import signals, SIGNALS
from .civil_atoms import ACTORS

WEIGHTS = {"content":.25,"attributes":.20,"complement":.30,"bm25":.15,"graph":.10}
LIMITS = dict(content=30, attributes=20, complement=30, bm25=20, graph=20)


def tokens(t):
    words = re.findall(r"\w+",t.casefold())
    return words + [a+" "+b for a,b in zip(words,words[1:])]


def lexical(texts):
    import numpy as np
    counts = [Counter(tokens(t)) for t in texts]
    n = len(counts)
    avg = max(1,sum(sum(c.values()) for c in counts)/n)
    postings = defaultdict(list)
    for i,c in enumerate(counts):
        length = sum(c.values())/avg
        for term,tf in c.items():
            postings[term].append((i,tf*2.2/(tf+1.2*(.25+.75*length))))
    scores = np.zeros((n,n),dtype=np.float32)
    for items in postings.values():
        idx,tf = zip(*items)
        idf = math.log((n+1)/(len(items)+.5))
        scores[np.ix_(idx,idx)] += idf*np.array(tf)
    return scores


def roles(a):
    used,defined = signals(a)
    concepts = {t["normalized"] for t in a["concepts"]}
    def labels(markers):
        out = set()
        for rule in markers:
            if "side" in markers[rule]:
                out.add(SIGNALS[rule.split(":")[0]][0]+":"+rule)
                continue
            for code in concepts:
                if code.startswith("SD-"):
                    continue
                if (code in ACTORS) == (rule=="SD-02"):
                    out.add(SIGNALS[rule][0]+":"+code)
        return sorted(out)
    return dict(provides=labels(defined),requires=labels(used))


def graph_links(edges, documents):
    refs = defaultdict(set)
    reverse = defaultdict(set)
    for edge in edges:
        if edge["relation"] == "SEMANTIC":
            continue
        a,b = edge["source_id"],edge["target_id"]
        if a in documents and a!=b:
            refs[a].add(b)
            reverse[b].add(a)
    links = defaultdict(dict)
    for a,targets in refs.items():
        for t in targets:
            if t in documents:
                links[a][t]=links[t][a]=1.0
            for b in reverse[t]-{a}:
                links[a][b]=max(links[a].get(b,0), .5/math.log2(2+len(reverse[t])))
    return links


def top(scores, eligible, limit):
    import numpy as np
    eligible = eligible & (scores>0)
    idx = np.flatnonzero(eligible)
    return idx[np.argsort(-scores[idx],kind="stable")[:limit]].tolist()


def explicit_supply(a):
    """A time mentioned in passing is not necessarily the definition of that time."""
    text = a["quote"].casefold()
    rules = {
        "event": r"(?:thời điểm|ngày)\b[^.;]{1,170}?\b(?:là|được xác định là|được tính từ) (?:thời điểm|ngày|khi)",
        "amount": r"(?:không (?:được )?vượt quá|tối đa|tối thiểu)\s*\d",
        "deadline": r"(?:chậm nhất|trong thời hạn|trong vòng)\s+\d+\s+(?:ngày|tháng|tuần|giờ)",
        "definition": r"được hiểu là|được định nghĩa là",
    }
    return {label for label,pattern in rules.items() if re.search(pattern,text)}


def fuse(rankings, docs, k=60, cap=4, protected=()):
    combined = defaultdict(dict)
    for channel, items in rankings.items():
        for rank,j in enumerate(items,1):
            combined[j][channel]=rank
    scores = {j:sum(WEIGHTS[c]/(k+r) for c,r in ranks.items()) for j,ranks in combined.items()}
    result = []
    seen = Counter()
    # Reserve at most ten places for precise supply/demand anchors.
    for j in sorted(combined,key=lambda j:(j not in protected,-scores[j],j)):
        if seen[docs[j]] >= cap:
            continue
        seen[docs[j]]+=1
        result.append((j,scores[j],combined[j]))
        if len(result)>=30:
            break
    return result


def pinned_hits(reader, query, snapshot, atoms):
    """Rebind a PinnedCorpusReader response to exact, versioned sample atoms."""
    result = reader.search(query)
    if result.get("state")!="VERIFIED_FOR_SCOPE" or result.get("corpus_snapshot_id")!=snapshot:
        raise ValueError("UNVERIFIED_RETRIEVAL")
    hits = {}
    for row in result["evidence"]:
        for a in atoms:
            if (row["document_id"] == a["document_id"] and row["version"] == a["version"]
                    and a["source_ref"] in row["source_refs"] and a["quote"].strip()
                    and a["quote"] in row["quote"]):
                hits[a["id"]] = row["evidence_id"]
    return hits


def rank_all(atoms, matrix, attr_idx, doc_keys, edges, *, reader=None, snapshot=None, queries=()):
    import numpy as np
    n=len(atoms)
    if n>2050 or len(matrix)!=n+len(attr_idx)+len(doc_keys):
        raise ValueError("PILOT_MATRIX_SHAPE")
    docs = [a["document_id"] for a in atoms]
    doc_map = {d:i for i,d in enumerate(doc_keys)}
    by_doc = np.array([doc_map[d] for d in docs])
    content = matrix[:n] @ matrix[:n].T
    av = np.zeros_like(matrix[:n])
    av[attr_idx] = matrix[n:n+len(attr_idx)]
    attrs = av @ av.T
    dv = matrix[-len(doc_keys):]
    context = (dv @ dv.T)[np.ix_(by_doc,by_doc)]
    lex = lexical([a["quote"] for a in atoms])
    links = graph_links(edges,set(docs))
    signatures = [roles(a) for a in atoms]
    explicit = [explicit_supply(a) for a in atoms]
    postings = defaultdict(set)
    for i,s in enumerate(signatures):
        for key in s["provides"]:
            postings[key].add(i)
    version = np.array([a["version"] for a in atoms])
    for i,a in enumerate(atoms):
        eligible = (by_doc!=by_doc[i]) & (version!=version[i])
        overlap = defaultdict(list)
        for key in signatures[i]["requires"]:
            for j in postings[key]:
                if eligible[j]:
                    overlap[j].append(key)
        complement=np.zeros(n)
        precise=set()
        for j,keys in overlap.items():
            if any(key.split(":")[0] in explicit[j] for key in keys):
                precise.add(j)
            complement[j]=int(j in precise)+sum(1/math.log2(2+len(postings[k])) for k in keys)+.12*content[i,j]
        graph=np.array([links[docs[i]].get(d,0) for d in docs])*(1+content[i])
        verified = {}
        if reader is not None and a["id"] in queries:
            if not snapshot:
                raise ValueError("SNAPSHOT_REQUIRED")
            verified = pinned_hits(reader,a["quote"],snapshot,atoms)
            for j,other in enumerate(atoms):
                if other["id"] in verified:
                    graph[j] += 2
        scores=dict(content=.92*content[i]+.08*context[i],attributes=attrs[i],
                    complement=complement,bm25=lex[i],graph=graph)
        ranks={name:top(values,eligible,LIMITS[name]) for name,values in scores.items()}
        candidates=[]
        protected = [j for j in ranks["complement"] if j in precise][:10]
        for j,score,channels in fuse(ranks,docs,protected=protected):
            candidates.append(dict(target=atoms[j]["id"],reserved=j in protected, score=round(score,8), ranks=channels,
                                   similarities={k:round(float(scores[k][j]),6) for k in channels},
                                   shared=overlap.get(j,[]),evidence_id=verified.get(atoms[j]["id"])))
        # Separate review lane, not counted in top-k or automatically accepted.
        included = {r["target"] for r in candidates}
        extra = [dict(target=atoms[j]["id"],shared=overlap[j]) for j in sorted(overlap)
                 if (j in precise or len(overlap[j])>=2) and atoms[j]["id"] not in included]
        yield dict(source=a["id"],status="CANDIDATE",**signatures[i],candidates=candidates,
                   strong_extra=extra,baseline=[atoms[j]["id"] for j in ranks["bm25"]],
                   vector_only=[atoms[j]["id"] for j in top(content[i],eligible,30)])
