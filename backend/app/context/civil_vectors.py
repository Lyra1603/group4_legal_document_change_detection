"""Bounded Jina client for offline retrieval pilots. No fallback to a chat key."""
import hashlib
import json
from pathlib import Path
import sqlite3
import time

import httpx
import numpy as np

MODEL = "jina-embeddings-v4"
DIM = 2048
URL = "https://api.jina.ai/v1/embeddings"
PROFILE = f"civil-v1:{MODEL}:{DIM}:text-matching"


def fingerprint(text):
    return hashlib.sha256((PROFILE + "\0" + text).encode()).hexdigest()


class VectorCache:
    def __init__(self, folder, settings, client=None, limit=400000):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder/"jina.sqlite")
        self.db.execute("CREATE TABLE IF NOT EXISTS vectors (id TEXT PRIMARY KEY, data BLOB)")
        self.db.execute("CREATE TABLE IF NOT EXISTS calls (stage TEXT, n INT, tokens INT, ts REAL)")
        self.client = client or httpx.Client(timeout=80, follow_redirects=False)
        self.settings = settings
        self.limit = limit

    def close(self):
        self.db.close()
        self.client.close()

    def usage(self):
        return {s:dict(calls=n, inputs=m, tokens=t) for s,n,m,t in
                self.db.execute("SELECT stage,count(*),sum(n),sum(tokens) FROM calls GROUP BY stage")}

    def _batch(self, stage, texts):
        s = self.settings
        key = s.get("AI_EMBEDDING_API_KEY", "")
        if (not key.startswith("jina_") or s.get("AI_EMBEDDING_BASE_URL") != URL or
                s.get("AI_EMBEDDING_MODEL") != MODEL or s.get("AI_EMBEDDING_DIM") != str(DIM)):
            raise ValueError("JINA_CONFIGURATION_REQUIRED")
        spent = sum(x["tokens"] for x in self.usage().values())
        if spent + sum(len(t.encode())+32 for t in texts) > self.limit:
            raise ValueError("PILOT_TOKEN_LIMIT")
        for retry in range(4):
            res = self.client.post(URL, headers={"Authorization":"Bearer "+key},
                                   json=dict(model=MODEL, task="text-matching", dimensions=DIM,
                                             normalized=True, input=texts))
            if res.status_code != 429 or retry == 3:
                break
            time.sleep(min(75, max(5, int(res.headers.get("retry-after","20")))))
        if not res.is_success:
            raise ValueError(f"JINA_HTTP_{res.status_code}")
        body = res.json()
        tokens = body.get("usage",{}).get("total_tokens")
        if type(tokens) is not int or tokens <= 0:
            raise ValueError("MISSING_PROVIDER_USAGE")
        with self.db:
            self.db.execute("INSERT INTO calls VALUES (?,?,?,?)", (stage,len(texts),tokens,time.time()))
        rows = sorted(body["data"],key=lambda r:r["index"])
        if [r["index"] for r in rows] != list(range(len(texts))):
            raise ValueError("EMBEDDING_ORDER")
        matrix = np.array([row["embedding"] for row in rows], dtype="<f4")
        norms = np.linalg.norm(matrix,axis=1)
        if (matrix.shape != (len(texts), DIM) or not np.isfinite(norms).all() or (norms<=0).any()):
            raise ValueError("INVALID_VECTOR")
        with self.db:
            self.db.executemany("INSERT INTO vectors VALUES (?,?)",
                                [(fingerprint(t),(v/n).tobytes()) for t,v,n in zip(texts,matrix,norms)])
        print(stage, "inputs", len(texts), "tokens", tokens, "total", spent+tokens, flush=True)

    def vectors(self, texts, stage):
        ids = [fingerprint(t) for t in texts]
        known = {r[0] for r in self.db.execute("SELECT id FROM vectors")}
        missing = list(dict.fromkeys(t for t,k in zip(texts,ids) if k not in known))
        batch, size = [], 0
        for text in missing:
            if len(text.encode()) > 12000:
                raise ValueError("INPUT_TOO_LONG")
            if len(batch) >= 64 or size+len(text.encode()) > 35000:
                self._batch(stage,batch)
                batch,size = [],0
            batch.append(text)
            size += len(text.encode())
        if batch:
            self._batch(stage,batch)
        return np.stack([np.frombuffer(self.db.execute("SELECT data FROM vectors WHERE id=?",(k,)).fetchone()[0],
                                       dtype="<f4") for k in ids])
