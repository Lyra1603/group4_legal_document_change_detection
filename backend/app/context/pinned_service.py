"""Source-bound report context service, independent of provider configuration."""
from collections import OrderedDict
from copy import deepcopy
from threading import Lock
from hashlib import sha256
from ..demo_runner import run_demo_analysis
from ..change_analysis.semantic_provider import SemanticModel
from .lightrag_client import RetrievalError

class PinnedContextService:
    def __init__(self, reader, *, settings=None):
        self.reader=reader
        self.semantic_model=SemanticModel.from_settings(settings or {})
        self.comparisons=OrderedDict()
        self.gate=Lock()

    @property
    def configured(self): return self.reader.client.ready

    def status(self): return self.reader.status()

    def context(self, comparison_id):
        return deepcopy(self.comparisons.get(comparison_id))

    def compare(self, parsed, comparison_id, deadline, *, catalog=None, **kwargs):
        if not self.gate.acquire(blocking=False):
            raise RetrievalError('DEMO_BUSY')

        try:
            provider=self.reader.report_context(parsed, deadline)
            artifact=dict(state='PARTIAL',issues=['PINNED_SOURCE_SCOPE_LIMITED'],items=[],graph=None,
                          index_scope='SELECTED_DOCX_BLOCKS_ONLY',retrieval_attempted=False,
                          corpus_snapshot_id=self.reader.binding['snapshot_id'],full_corpus_indexed=False,relevance_status='NOT_ASSESSED')
            def capture(context, diff, registry):
                details=provider.details.get(context.amendment['amendment_id'],{})
                bindings=details.get('source_bindings',[])
                enriched=[]
                for evidence in context.verified_evidence:
                    match=next((b for b in bindings if b['report_document_id']==evidence['document_id']
                        and b['source_refs']==evidence['source_refs']
                        and b['quote_sha256']==sha256(evidence['quote'].encode()).hexdigest()),None)
                    enriched.append({**evidence,**(dict(evidence_id=match['evidence_id'],
                        corpus_document_id=match['corpus_document_id'],version=match['version']) if match else {})})
                artifact['items'].append(dict(amendment_id=context.amendment['amendment_id'],
                    verified=bool(context.verified_evidence and not context.issues),evidence=enriched,
                    source_verified=bool(context.verified_evidence and not context.issues),relevance_status='NOT_ASSESSED',
                    general_context=context.amendment['context']['general_context'],issues=context.issues,
                    corpus_source_bindings=bindings,omitted_documents=details.get('omitted_documents',[])))
            try:
                kwargs.setdefault("semantic_model", self.semantic_model)
                result=run_demo_analysis(parsed,comparison_id,deadline,context_provider=provider,
                    context_sink=capture,base_catalog=catalog,**kwargs)
                artifact['retrieval_attempted']=provider.attempted
                if not provider.attempted:artifact['state']='NOT_RUN'
                return result
            finally:
                self.comparisons[comparison_id]=artifact
                while len(self.comparisons)>10:self.comparisons.popitem(last=False)
        finally:
            self.gate.release()

    def close(self): return []  # The CLI owns the server/container lifecycle.
