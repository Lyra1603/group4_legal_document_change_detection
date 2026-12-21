import importlib.util
import tempfile
import unittest
from unittest.mock import Mock

if importlib.util.find_spec("numpy") and importlib.util.find_spec("httpx"):
    import numpy as np
    import httpx
    from backend.app.context.civil_vectors import VectorCache, MODEL, URL, DIM
    from backend.app.context.civil_rank import rank_all, explicit_supply, fuse, pinned_hits, roles
    from test.context_suite.test_civil_scope import fixture


@unittest.skipUnless("np" in globals(), "install requirements-civil-pilot.txt")
class RetrievalTests(unittest.TestCase):
    def setUp(self):
        self.cases,self.atoms = fixture()
        self.settings=dict(AI_EMBEDDING_API_KEY="jina_test",AI_EMBEDDING_BASE_URL=URL,
                           AI_EMBEDDING_MODEL=MODEL,AI_EMBEDDING_DIM=str(DIM))
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def cache(self,reply,limit=500):
        client=httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json=reply)))
        cache=VectorCache(self.tmp.name,self.settings,client=client,limit=limit)
        self.addCleanup(cache.close)
        return cache

    def test_cache_dedup_order_budget(self):
        response=dict(usage=dict(total_tokens=7),data=[
            dict(index=1,embedding=[0,1]+[0]*(DIM-2)),dict(index=0,embedding=[1]+[0]*(DIM-1))])
        cache=self.cache(response)
        matrix=cache.vectors(["A","B","A"],"2A")
        self.assertEqual(matrix[:,:2].tolist(),[[1,0],[0,1],[1,0]])
        cache.settings={}
        self.assertTrue(np.array_equal(matrix,cache.vectors(["A","B","A"],"2B")))
        self.assertEqual(cache.usage(),{"2A":dict(calls=1,inputs=2,tokens=7)})
        cache.settings=self.settings
        cache.limit=8
        with self.assertRaisesRegex(ValueError,"PILOT_TOKEN_LIMIT"):
            cache.vectors(["C"],"2C")

    def test_no_chat_key_fallback(self):
        cache=self.cache({})
        cache.settings={"AI_LLM_API_KEY":"fake"}
        with self.assertRaisesRegex(ValueError,"JINA_CONFIGURATION_REQUIRED"):
            cache.vectors(["A"],"2A")

    def test_bad_dimensions_not_cached(self):
        cache=self.cache(dict(usage=dict(total_tokens=1),data=[dict(index=0,embedding=[1])]))
        with self.assertRaisesRegex(ValueError,"INVALID_VECTOR"):
            cache.vectors(["A"],"2A")
        self.assertEqual(cache.db.execute("select count(*) from vectors").fetchone()[0],0)

    def test_pinned_snapshot_and_source(self):
        a=next(iter(self.atoms.values()))
        reader=Mock()
        row=dict(document_id=a["document_id"],version=a["version"],source_refs=[a["source_ref"]],
                 quote=a["quote"],evidence_id="valid")
        reader.search.return_value=dict(state="VERIFIED_FOR_SCOPE",corpus_snapshot_id="s",evidence=[row])
        self.assertEqual(pinned_hits(reader,"query","s",[a]),{a["id"]:"valid"})
        row["version"]="other"
        self.assertFalse(pinned_hits(reader,"query","s",[a]))
        with self.assertRaisesRegex(ValueError,"UNVERIFIED_RETRIEVAL"):
            pinned_hits(reader,"query","other",[a])

    def test_recall_and_same_document_guard(self):
        items=list(self.atoms.values())
        docs=sorted({a["document_id"] for a in items})
        rng=np.random.default_rng(24)
        mat=rng.standard_normal((len(items)+len(docs),16))
        mat/=np.linalg.norm(mat,axis=1,keepdims=True)
        for r in rank_all(items,mat,[],docs,[]):
            targets=[x["target"] for x in r["candidates"]]
            self.assertEqual(len(targets),len(set(targets)))
            self.assertLessEqual(len(targets),30)
            for k in targets:
                self.assertNotEqual(self.atoms[k]["document_id"],self.atoms[r["source"]]["document_id"])

    def test_roles_and_reservations(self):
        for c in self.cases[43:]:
            a,b=self.atoms[c["source"]],self.atoms[c["target"]]
            overlap=set(roles(a)["requires"]) & set(roles(b)["provides"])
            self.assertTrue(any(key.split(":")[0] in explicit_supply(b) for key in overlap))
        self.assertFalse(explicit_supply(dict(quote="Khi hết thời hạn, các bên thỏa thuận lại.")))
        results=fuse({"content":[0,1,2],"bm25":[1,2]},["a","a","b"],cap=1,protected=[0])
        self.assertEqual([j for j,_,_ in results],[0,2])
