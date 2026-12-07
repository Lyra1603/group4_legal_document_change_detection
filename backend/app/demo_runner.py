"""Executable local demo runner. No fixture answers, mock model or implicit RAG.

The model decision is deferred. Semantic/scoring remain conservative null/review;
LightRAG is off, explicitly reported, rather than simulated as successful.
"""
import os
from copy import deepcopy
from .document_processing.effect_extractor import extract_effect_info
from .document_processing.target_lookup import verify_comparison_base
from .pipeline import AnalysisOutcome, check_deadline, issue
from .document_processing.document_adapter import adapt_documents
from .document_processing.amendment_linker import link_amendments
from .change_analysis.text_diff import compute_text_diff
from .change_analysis.semantic_diff import detect_semantic_changes
from .change_analysis.scorer import score_changes
from .context.context_builder import build_context, prepare_index
from .context.chunk_builder import build_chunks, pack_adjacent_chunks
from .context.source_registry import SourceRegistry
from .context.semantic_bridge import run_semantic_stage
from .schemas.report_validation import validate_amendment, validate_report, validate_sources


def _needs_review(value):
    if isinstance(value, dict):
        return value.get('needs_review') is True or any(_needs_review(v) for v in value.values())
    if isinstance(value, list):
        return any(_needs_review(v) for v in value)
    return False


def _known_sides(item):
    return ((item['operation']=='AMEND' and item['before_text'] is not None and item['after_text'] is not None)
        or (item['operation']=='ADD' and item['after_basis']=='QUOTED' and item['after_text'] is not None)
        or (item['operation']=='REPEAL' and item['after_basis']=='ABSENT' and item['before_text'] is not None))


def classify_demo_results(results):
    """Text comparison is usable even when semantics need review or changes=[].

    Supports AMEND pairs and source-bound ADD/REPEAL with known absence.
    A skipped/unresolved item alone
    is not a usable analysis; informational warnings alone do not force PARTIAL.
    """
    usable = [r for r in results if r['amendment']['applicability'] == 'APPLIES'
              and _known_sides(r['amendment'])
              and r['text_diff'] is not None]
    if not usable:
        return 'FAILED'
    if (len(usable) != len(results) or _needs_review(results)
            or any(r['semantic_diff'] is None or r['scoring'] is None for r in usable)):
        return 'PARTIAL'
    return 'SUCCESS'


def run_demo_analysis(parsed, comparison_id, deadline, *, context_client=None, context_sink=None, pack_context_blocks=False,
                      verified_base_number=None, base_catalog=None, expected_base_number=None):
    base = next(document for document in parsed if document.document.role == 'BASE')
    amendment = next(document for document in parsed if document.document.role == 'AMENDMENT')
    base_number = verify_comparison_base(base, amendment, base_catalog,
                                         expected_number=expected_base_number,
                                         verified_number=verified_base_number)
    boundary = adapt_documents(parsed)
    check_deadline(deadline)
    items, warnings = link_amendments(boundary, verified_base_number=base_number)
    source_effects = extract_effect_info(amendment)
    for item in items:
        item['effect_info']=deepcopy(source_effects)
        validate_amendment(item,boundary.documents,boundary.clauses)
    if not source_effects:
        warnings.append(issue('effect','EFFECT_INFO_NOT_EXTRACTED','Chưa trích được điều khoản hiệu lực/chuyển tiếp theo mẫu hỗ trợ; không kết luận văn bản không có quy định này.'))
    context_only_review_ids = {w['amendment_id'] for w in warnings
                               if w['code'] == 'CONTEXT_NOT_CONFIRMED'}
    if context_client is None:
        warnings.append(issue('context', 'LIGHTRAG_DISABLED', 'LightRAG chưa bật; đang dùng nguồn cục bộ, không giả lập retrieval.'))
    warnings.append(issue('semantic', 'LOCAL_BASELINE_ONLY', 'Demo quy tắc cục bộ; model chưa chọn, không tự xác nhận ngữ cảnh hoặc mức tác động.'))
    if context_client is None and any(p.document.role == 'REFERENCE' for p in parsed):
        warnings.append(issue('context', 'REFERENCES_NOT_ANALYZED', 'Đã đọc tài liệu tham chiếu nhưng chưa truy xuất/đối chiếu đầy đủ; không tự xác nhận đủ ngữ cảnh.'))
    # Version labels here mean uploaded content identity only, not legal effect.
    versions = {d: 'uploaded-source' for d in boundary.documents}
    chunks = build_chunks(comparison_id, list(boundary.documents.values()), versions,
                          max_chunks=5000, max_chars=100000)
    if context_client is not None and items:
        # Explicit narrow coverage: index all source blocks cited by recognized
        # amendments plus uploaded reference blocks; never truncate silently.
        selected = set()
        for item in items:
            for evidence in [item['instruction'], *item['evidence']]:
                selected.update((evidence['document_id'], ref) for ref in evidence['source_refs'])
            for effect in item['effect_info']:
                for evidence in effect['evidence']:
                    selected.update((evidence['document_id'],ref) for ref in evidence['source_refs'])
        chunks = [c for c in chunks if (c.document_id, c.source_ref) in selected or c.role == 'REFERENCE']
        if pack_context_blocks:
            chunks = pack_adjacent_chunks(chunks, context_client.config.max_chunk_chars)
        warnings.append(issue('context', 'RETRIEVAL_SCOPE_LIMITED',
            'LightRAG chỉ index các block bằng chứng chỉ dẫn/đích và tài liệu tham chiếu đã nộp; chưa phải toàn bộ kho pháp luật.'))
    registry = SourceRegistry(chunks, list(boundary.documents.values()))
    results = []
    max_chars = int(os.getenv('POCS_DEMO_MAX_UNIT_CHARS', '12000'))
    if max_chars < 1:
        raise ValueError('POCS_DEMO_MAX_UNIT_CHARS must be positive')
    for item in items:
        check_deadline(deadline)
        if item['applicability'] != 'APPLIES' or not _known_sides(item):
            results.append({'amendment': item, 'text_diff': None, 'semantic_diff': None, 'scoring': None})
            continue
        if item['operation'] in {'ADD','REPEAL'}:
            if max(len(item['before_text'] or ''),len(item['after_text'] or '')) <= max_chars:
                diff=compute_text_diff({**item,'before_text':item['before_text'] or '', 'after_text':item['after_text'] or ''})
            else:
                diff=None
                warnings.append(issue('text_diff','DEMO_UNIT_TOO_LONG','Đơn vị vượt giới hạn demo; giữ thao tác chưa tính diff.'))
            results.append({'amendment':item,'text_diff':diff,'semantic_diff':None,'scoring':None})
            continue
        if max(len(item['before_text']), len(item['after_text'])) > max_chars:
            warnings.append({'stage': 'text_diff', 'code': 'DEMO_UNIT_TOO_LONG',
                             'message': 'Đơn vị sửa đổi vượt giới hạn độ dài của demo; chưa tính diff để tránh xử lý kéo dài.',
                             'amendment_id': item['amendment_id']})
            results.append({'amendment': item, 'text_diff': None, 'semantic_diff': None, 'scoring': None})
            continue
        context, text, semantic = run_semantic_stage(item,
            context_prepare=lambda value: prepare_index(value, registry, context_client),
            context_work=lambda value, diff: build_context(value, registry, context_client, text_diff=diff),
            text_diff=compute_text_diff,
            semantic_diff=lambda enriched, diff: detect_semantic_changes(
                enriched, diff, review_is_context_only=(
                    item['amendment_id'] in context_only_review_ids
                    and enriched['review_reason'] == item['review_reason'])))
        validate_amendment(context.amendment, boundary.documents, boundary.clauses)
        score = score_changes(semantic)
        result = {'amendment': context.amendment, 'text_diff': text, 'semantic_diff': semantic, 'scoring': score}
        validate_sources(result, boundary.documents)
        if context_sink is not None:
            context_sink(context, text, registry)
        warnings.extend(context.issues)
        results.append(result)
    status = classify_demo_results(results)
    if status == 'FAILED':
        warnings.append(issue('analysis', 'NO_USABLE_ANALYSIS',
                              'Đã xử lý đầu vào nhưng chưa tạo được mục phân tích dùng được; xem chỉ dẫn và lý do đi kèm. Không kết luận không có thay đổi.'))
    report = {'comparison_id': comparison_id,
              'base_document': next(p.document.identity() for p in parsed if p.document.role == 'BASE'),
              'amendment_document': next(p.document.identity() for p in parsed if p.document.role == 'AMENDMENT'),
              'reference_documents': [p.document.identity() for p in parsed if p.document.role == 'REFERENCE'],
              'status': status, 'results': results, 'warnings': warnings, 'errors': []}
    validate_report(report)
    return AnalysisOutcome(status, results, warnings, [])
