"""Multipart endpoints for the shared demo S workflow."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field
from .app.direct_report_docx import build_direct_report_docx

from .app.change_analysis.indirect_conclusion import conclude_indirect_impacts
from .app.change_analysis.direct_conclusion import conclude_target, conclude_s
from .app.change_analysis.indirect_explanation import (
    ImpactAssessment, IndirectExplanationRun, provision_locator, rule_source_windows,
)
from .app.context.indirect_impact import analyze_indirect
from .app.context.related_provisions import analyze_related_provisions
from .app.document_processing.effect_extractor import extract_effect_info
from .app.document_processing.target_lookup import base_document_numbers, discover_targets, file_digest, index_candidates
from .app.pipeline import PipelineInputError, run_comparison
from .app.s_analysis import Analysis, AnalysisStore, PersistentAnalysisStore, snapshot_id, source_binding
from .app.schemas.contracts import instruction_id
from .main import DEADLINE_SECONDS, MAX_REFERENCE_FILES, _comparison_lock, _save_upload
from .app.context.version_history import check_versions, describe_v1, provision_history, reconstruct_provision
from .app.s_scope import check_scope, civil_metadata


class ReviewDecision(BaseModel):
    claim_id: str = Field(min_length=1, max_length=512)
    comparison_id: str = Field(min_length=1, max_length=128)
    status: Literal['PENDING', 'AGREE', 'REJECT']


class SemanticBQuery(BaseModel):
    amendment_id: str | None = Field(default=None, min_length=1, max_length=512)
    target_id: str = Field(min_length=1, max_length=128)
    comparison_id: str = Field(min_length=1, max_length=128)


def add_analysis_routes(app, catalog, inspect_upload, get_context=None, get_graph=None, decorate_lookup=None,
                        *, snapshot_root=None, impact_model=None, direct_model=None, semantic_b=None, analysis_store_path=None):
    store = PersistentAnalysisStore(analysis_store_path) if analysis_store_path is not None else AnalysisStore()
    scope_root = getattr(app.state, 'scope_root', Path(__file__).resolve().parents[1])
    version_history = getattr(app.state, 'version_history', lambda: None)

    # catalog() publishes a new mapping on reload and never mutates old ones.
    index_lock = Lock()
    indexed = prepared = None

    def lookup_index():
        nonlocal indexed, prepared
        with index_lock:
            current = catalog()
            if current is not indexed:
                entries = tuple(current.values())
                prepared = entries, snapshot_id(entries), index_candidates(entries)
                indexed = current
            return prepared

    def warm_lookup():
        lookup_index()
        civil_metadata(scope_root)
        version_history()

    @app.post('/api/demo/analyses')
    def start_analysis(response: Response, doc_s: Annotated[UploadFile, File()]):
        response.headers['Cache-Control'] = 'no-store'

        started = monotonic()
        timings = []

        def mark(stage):
            nonlocal started
            now = monotonic()
            timings.append(f'{stage};dur={(now - started) * 1000:.1f}')
            started = now

        def inspect(parsed):
            mark('parse')
            entries, snapshot, by_number = lookup_index()
            mark('catalog')
            lookup = discover_targets(parsed, entries, by_number=by_number)
            if decorate_lookup is not None:
                lookup = decorate_lookup(lookup)
            binding = source_binding(parsed.document, file_digest(parsed.document.path))
            _, numbers = base_document_numbers(parsed.tree['source_blocks'])
            matched = (item for target in lookup['targets']
                       for item in by_number.get(target['document_number'], ()))
            scope = check_scope(numbers[0] if len(numbers) == 1 else None, lookup, matched, civil_metadata(scope_root))
            effects = extract_effect_info(parsed)
            mark('lookup')
            versions = check_versions(version_history(), lookup,
                                      lookup['amendment_document']['document_date'],
                                      numbers[0] if len(numbers) == 1 else None,
                                      binding['content_sha256'], effects)
            mark('versions')
            report = store.add(Analysis(binding, snapshot, len(entries), lookup,
                                        effects, scope_check=scope, version_check=versions))
            mark('store')
            response.headers['Server-Timing'] = ', '.join(timings)
            return report

        return inspect_upload(doc_s, 's', 'AMENDMENT', inspect)

    @app.get('/api/demo/analyses')
    def recent_analyses(response: Response):
        response.headers['Cache-Control'] = 'no-store'
        return {'analyses': store.recent() if analysis_store_path is not None else []}

    @app.get('/api/demo/analyses/{analysis_id}')
    def get_analysis(analysis_id: str, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with store.access(analysis_id) as analysis:
            return analysis.report()

    @app.patch('/api/demo/analyses/{analysis_id}/review-decisions')
    def update_review_decision(analysis_id: str, decision: ReviewDecision, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with store.access(analysis_id) as analysis:
            analysis.set_review_decision(decision.claim_id, decision.comparison_id, decision.status)
            return {'review_decisions': dict(analysis.review_decisions)}

    @app.get('/api/demo/analyses/{analysis_id}/report.docx')
    def download_direct_report(analysis_id: str):
        with store.access(analysis_id) as analysis:
            report = analysis.report()
        return Response(build_direct_report_docx(report),
                        media_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                        headers={'Content-Disposition': f'attachment; filename="bao-cao-s-{analysis_id}.docx"',
                                 'Cache-Control': 'no-store'})

    @app.post('/api/demo/analyses/{analysis_id}/semantic-b')
    def retrieve_semantic_b(analysis_id: str, body: SemanticBQuery, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        with store.access(analysis_id) as analysis:
            target = analysis.target(body.target_id)
            comparison = analysis.comparisons.get(body.target_id)
            if comparison is None or comparison['report']['comparison_id'] != body.comparison_id:
                raise HTTPException(409, detail=dict(code='SEMANTIC_B_COMPARISON_CHANGED',
                    message='Báo cáo đích đã thay đổi. Hãy mở đối chiếu hiện tại rồi thử lại.'))
            if semantic_b is None:
                raise HTTPException(409, detail=dict(code='SEMANTIC_B_INDEX_REQUIRED',
                    message='Cần mở bản demo có kho LightRAG được ghim theo snapshot.'))
            comparison['semantic_b_search'] = semantic_b(target['document_number'], comparison, body.amendment_id)
            search = comparison['semantic_b_search']
            if search.get('seed'):
                search['history'] = provision_history(analysis.version_check, target['document_number'],
                                                      comparison.get('selection') or {}, search['seed']['locator'])
                if search['history']['links'] and get_graph:
                    reconstruct_provision(search['history'], get_graph(), scope_root, comparison, search['seed'])
                if impact_model and impact_model.mode == 'LLM_LIVE':
                    from .app.change_analysis.candidate_impact import assess_candidates
                    sources = [edge['dependent_source'] for edge in search.get('verified_graph_edges', [])
                               if edge.get('dependent_source')]
                    sources.extend(search.get('candidates', []))
                    if sources:
                        assess_candidates({**search, 'candidates': sources}, comparison, impact_model,
                                          monotonic() + 60)
            comparison.setdefault('semantic_b_searches', {})[body.amendment_id or '__default__'] = comparison['semantic_b_search']
            return analysis.report()

    @app.post('/api/demo/analyses/{analysis_id}/targets/{target_id:path}')
    def compare_analysis_target(
        analysis_id: str, target_id: str, response: Response,
        doc_v1: Annotated[UploadFile, File()],
        doc_s: Annotated[UploadFile, File()],
        candidate_id: Annotated[str | None, Form()] = None,
        reference_files: Annotated[list[UploadFile] | None, File()] = None,
    ):
        response.headers['Cache-Control'] = 'no-store'
        references = reference_files or []
        deadline = monotonic() + DEADLINE_SECONDS
        try:
            with store.access(analysis_id) as analysis:
                target = analysis.target(target_id)
                try:
                    from .app.analysis_progress import notify
                    notify('READING')
                    report, bindings, selection, source_blocks, deadline = compare_target(
                        analysis, target, doc_v1, doc_s, references, candidate_id, catalog, app.state.analysis_runner,
                        capture_sources=bool(impact_model and impact_model.mode in {'LLM_LIVE', 'LLM_MOCK'}))
                    if report['errors']:
                        problem = report['errors'][0]
                        analysis.attempt_errors[target_id] = {'code': problem['code'], 'message': problem['message']}
                    elif report['status'] == 'FAILED' and target_id in analysis.comparisons:
                        analysis.attempt_errors[target_id] = {
                            'code': 'REPLACEMENT_COMPARISON_FAILED',
                            'message': 'Lần đối chiếu mới chưa có kết quả dùng được. Báo cáo trước vẫn được giữ.',
                        }
                    else:
                        candidate = next((row for row in target['candidates'] if row['id'] == candidate_id), None)
                        selection['corpus_copy'] = describe_v1(
                            version_history(), candidate, bindings['v1']['content_sha256'], target)
                        analysis.save_comparison(target_id, report, bindings, selection,
                                                 get_context(report["comparison_id"]) if get_context else None)
                        comparison = analysis.comparisons[target_id]
                        if analysis.version_check:
                            comparison['provision_histories'] = {
                                row['amendment']['amendment_id']: provision_history(
                                    analysis.version_check, target_id, selection, row['amendment']['target_locator'])
                                for row in report['results']
                                if row.get('text_diff') and row['amendment'].get('target_locator')
                            }
                        notify("SUMMARY")
                        summary_deadline = min(deadline, monotonic() + 20)
                        analysis.comparisons[target_id]['direct_conclusion'] = conclude_target(
                            target_id, report, target['instructions'], direct_model, deadline=summary_deadline)
                        analysis.direct_conclusion = conclude_s(
                            [comparison['direct_conclusion'] for comparison in analysis.comparisons.values()
                             if 'direct_conclusion' in comparison], direct_model, deadline=summary_deadline)
                        if get_graph is not None:
                            notify("INDIRECT")
                            graph = get_graph()
                            analysis.indirect[target_id] = analyze_indirect(graph, target_id, report, bindings)
                            if graph is not None:
                                grouped = {}
                                for instruction in target['instructions']:
                                    grouped.setdefault(instruction_id(instruction), []).append(instruction)
                                instructions = {key: values[0] for key, values in grouped.items()
                                                if all(row == values[0] for row in values)}
                                analysis.related_reviews[target_id] = analyze_related_provisions(
                                    graph, snapshot_root, target_id, report, bindings, instructions)
                                if impact_model and impact_model.mode in {'LLM_LIVE', 'LLM_MOCK'}:
                                    review = analysis.related_reviews[target_id]
                                    explain_verified_impacts(
                                        review, graph.rule_edges, impact_model, None, report, bindings,
                                        source_blocks, deadline)
                                    all_candidates = [item for target_review in analysis.related_reviews.values()
                                                      for item in target_review['items']]
                                    analysis.related_conclusion = conclude_indirect_impacts(
                                        all_candidates, impact_model, deadline)
                            else:
                                analysis.related_reviews.pop(target_id, None)
                                analysis.related_conclusion = None
                except PipelineInputError as exc:
                    analysis.attempt_errors[target_id] = {'code': exc.code, 'message': str(exc)}
                except HTTPException as exc:
                    analysis.attempt_errors[target_id] = exc.detail
                return analysis.report()
        finally:
            for upload in [doc_v1, doc_s, *references]:
                upload.file.close()

    return warm_lookup


def compare_target(analysis, target, base, amendment, references, candidate_id, catalog, runner, *, capture_sources=False):
    if len(references) > MAX_REFERENCE_FILES:
        raise PipelineInputError('TOO_MANY_REFERENCES', 'Quá số file tham chiếu cho phép.')
    if not _comparison_lock.acquire(blocking=False):
        raise PipelineInputError('COMPARISON_BUSY', 'Máy chủ đang đối chiếu. Hãy thử lại.')
    try:
        deadline = monotonic() + DEADLINE_SECONDS
        with TemporaryDirectory(prefix='pocs_s_target_') as temporary:
            directory = Path(temporary)
            sources = [base, amendment, *references]
            roles = [('v1', 'BASE'), ('s', 'AMENDMENT')]
            roles.extend((f'ref_{i}', 'REFERENCE') for i in range(1, len(references) + 1))
            total = [0]
            documents = [_save_upload(upload, directory, i, doc_id, role, total, deadline)
                         for i, (upload, (doc_id, role)) in enumerate(zip(sources, roles))]
            digests = {doc.document_id: file_digest(doc.path) for doc in documents}
            if digests['s'] != analysis.amendment_document['content_sha256']:
                raise PipelineInputError('ANALYSIS_SOURCE_MISMATCH', 'File S đã thay đổi. Hãy tìm đích lại.')
            expected = target['document_number']
            candidate = next((value for value in target['candidates'] if value['id'] == candidate_id), None)
            if candidate_id and (not candidate or
                    sha256(f"{expected}:{digests['v1']}".encode()).hexdigest() != candidate_id):
                raise PipelineInputError('V1_CANDIDATE_CHANGED', 'File V1 không khớp ứng viên đã chọn trong lượt này.')
            selection = {
                'kind': ('DEMO_AUTO_MATCH' if target['status'] == 'AUTO_MATCH' else 'CATALOG_SELECTED')
                        if candidate else 'UPLOADED',
                'candidate_id': candidate_id,
                'reason': (target['selection_reason'] if candidate else
                           'V1 do người dùng bổ sung. Đã kiểm tra số hiệu và ghi checksum bản chụp. '
                           'Chưa xác minh đây là phiên bản lịch sử trước ngày sửa đổi.'),
                'historical_version_verified': False,
            }

            source_blocks = {}

            def analyze(parsed, comparison_id, inner_deadline):
                if capture_sources:
                    source_blocks.update({
                        doc.document.document_id: {block['source_ref']: block['text']
                                                   for block in doc.tree['source_blocks']}
                        for doc in parsed if doc.document.document_id in {'s', 'v1'}
                    })
                def identity_catalog():
                    entries = tuple(catalog().values())
                    if snapshot_id(entries) != analysis.catalog_snapshot_id:
                        raise PipelineInputError('V1_CATALOG_CHANGED',
                                                 'Danh mục V1 đã đổi. Hãy tìm lại văn bản gốc từ S.')
                    return entries

                return runner(parsed, comparison_id, inner_deadline,
                                         catalog=identity_catalog, expected_base_number=expected)

            report = run_comparison(documents, str(uuid4()), deadline=deadline, analysis_runner=analyze)
            bindings = {doc.document_id: source_binding(doc, digests[doc.document_id],
                        candidate['source'] if candidate and doc.document_id == 'v1' else None)
                        for doc in documents}
            return report, bindings, selection, source_blocks, deadline
    finally:
        _comparison_lock.release()


def rule_conclusion(impact):
    """Kết luận của quy tắc cho một nhận định, tách khỏi trạng thái rà soát của người dùng.

    Luồng rà soát đồ thị giữ `status` ở NEEDS_REVIEW vì kết luận cuối thuộc về người
    rà soát, còn kết luận của `verify_change` nằm ở `impact_status`. Các nhận định
    không có quy tắc đánh giá thì không có kết luận để kiểm chứng.
    """
    if impact.get('impact_basis') in {'RULE_VERIFIED', 'CITATION_SECTION_MEANING_CHANGED'}:
        return impact['impact_status']
    if impact.get('impact_basis'):
        return 'NEEDS_REVIEW'
    return impact['status']


def explain_verified_impacts(result, edges, model, transport, report, bindings, source_blocks, deadline):
    """Add source-bound explanations without changing matching or review decisions."""
    edge_by_id = {edge.get('id'): edge for edge in edges}
    rows = {row['amendment']['amendment_id']: row for row in report['results']}
    run = IndirectExplanationRun(model, deadline, transport=transport)
    for impact in [*result['items'], *result.get('references', ())]:
        row = rows.get(impact.get('amendment_id'))
        amendment = row['amendment'] if row else None
        related = impact.get('related_provision')
        edge = edge_by_id.get(impact.get('edge_id'), {})
        impact['explanation'] = dict(state='NEEDS_REVIEW', mode=model.mode,
                                     issue='INDIRECT_INSUFFICIENT_EVIDENCE', points=[])
        impact['verification'] = dict(state='NEEDS_REVIEW', status='NEEDS_REVIEW',
                                      issue='INDIRECT_INSUFFICIENT_EVIDENCE')
        impact['evidence'] = []
        if related:
            related['locator'] = provision_locator(related)
        if amendment is not None:
            impact['instruction_id'] = instruction_id(amendment['instruction'])
        try:
            sources = rule_source_windows(impact, amendment, source_blocks, bindings, edge,
                                          row['text_diff'] if row else None)
            impact['evidence'] = [source.model_dump() for source in sources]
            if row and row['text_diff'] is not None and related:
                assessment = ImpactAssessment(
                    instruction_id=impact['instruction_id'], text_diff=row['text_diff'], edge_id=impact['edge_id'],
                    related_provision={key: related[key] for key in ('document_id', 'number', 'locator', 'version_sha256')},
                    status=rule_conclusion(impact), reason=impact['reason'],
                    limits=impact.get('limits', ()), evidence=sources,
                )
                explanation = run.explain(assessment, amendment, source_blocks, bindings)
                impact.update(explanation=explanation['explanation'], evidence=explanation['evidence'],
                              verification=explanation['verification'])
        except (KeyError, TypeError, ValueError):
            # A missing source window does not discard a decision made by the rule.
            continue
