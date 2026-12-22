"""Executable comparison with local rules and optional source-checked LLM analysis."""
import os
import re
from copy import deepcopy
from .document_processing.effect_extractor import extract_effect_info
from .document_processing.target_lookup import verify_comparison_base
from .pipeline import AnalysisOutcome, check_deadline, issue
from .document_processing.document_adapter import adapt_documents
from .document_processing.amendment_linker import link_amendments
from .change_analysis.text_diff import compute_text_diff
from .change_analysis.llm_semantic import SemanticRun
from .analysis_progress import notify, listener
from .change_analysis.semantic_diff import detect_semantic_changes
from .change_analysis.scorer import score_changes
from .context.context_builder import ContextBuild, _failure, build_context, prepare_index
from .context.chunk_builder import build_chunks, pack_adjacent_chunks, split_long_chunks
from .context.lightrag_client import RetrievalError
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


_ARTICLE_OF_LOCATOR = re.compile(r'^Điều\s+(\d+[a-zđ]?)\b', re.I)


def analysis_order(items, priority_articles):
    """Stable item indexes ordered by source-grounded article priority."""
    if not priority_articles:
        return list(range(len(items)))

    def priority(index):
        match = _ARTICLE_OF_LOCATOR.match(items[index].get('target_locator') or '')
        return not (match and match[1].casefold() in priority_articles)

    return sorted(range(len(items)), key=priority)


def run_demo_analysis(parsed, comparison_id, deadline, *, context_client=None, context_sink=None, graph_sink=None, pack_context_blocks=False,
                      priority_articles=(),
                      before_long_batch=None, context_provider=None, open_index=None,
                      verified_base_number=None, base_catalog=None, expected_base_number=None, semantic_model=None):
    base = next(document for document in parsed if document.document.role == 'BASE')
    amendment = next(document for document in parsed if document.document.role == 'AMENDMENT')
    base_number = verify_comparison_base(base, amendment, base_catalog,
                                         expected_number=expected_base_number,
                                         verified_number=verified_base_number)
    notify('LINKING')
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
    max_chars = int(os.getenv('POCS_DEMO_MAX_UNIT_CHARS', '12000'))
    if max_chars < 1:
        raise ValueError('POCS_DEMO_MAX_UNIT_CHARS must be positive')
    notify('TEXT')
    diffs = {}
    preview = []
    for item in items:
        if item['applicability'] != 'APPLIES' or not _known_sides(item):
            continue
        check_deadline(deadline)
        before, after = item['before_text'] or '', item['after_text'] or ''
        if max(len(before), len(after)) > max_chars:
            continue
        key = item['amendment_id']
        diffs[key] = compute_text_diff({**item, 'before_text': before, 'after_text': after})
        if listener.get() and len(preview) < 10:
            preview.append(dict(id=key, before=item['before_text'], after=item['after_text'],
                                changes=[{k: c[k] for k in ('old_start', 'old_end', 'new_start', 'new_end')}
                                         for c in diffs[key]['changes']]))
    notify('TEXT_READY', preview=preview, diff_count=len(diffs))
    if open_index is not None:
        if any(i['operation'] == 'AMEND' and i['amendment_id'] in diffs for i in items):
            context_client = open_index()
        else:
            warnings.append(issue('context', 'RETRIEVAL_NO_ELIGIBLE_AMENDMENT',
                                  'Không có mục sửa đổi (AMEND) đủ điều kiện tính Text Diff để truy xuất.'))
    elif context_client is None and context_provider is None:
        warnings.append(issue('context', 'LIGHTRAG_DISABLED', 'LightRAG chưa bật; đang dùng nguồn cục bộ, không giả lập retrieval.'))
    if semantic_model is None or semantic_model.mode == 'LOCAL_BASELINE':
        warnings.append(issue('semantic', 'LOCAL_BASELINE_ONLY', 'Demo quy tắc cục bộ; model chưa bật, ngữ cảnh và mức tác động có thể cần review.'))
    if context_client is None and context_provider is None and any(p.document.role == 'REFERENCE' for p in parsed):
        warnings.append(issue('context', 'REFERENCES_NOT_ANALYZED', 'Đã đọc tài liệu tham chiếu nhưng chưa truy xuất/đối chiếu đầy đủ; không tự xác nhận đủ ngữ cảnh.'))
    # Version labels here mean uploaded content identity only, not legal effect.
    versions = {d: 'uploaded-source' for d in boundary.documents}
    # Only the private index has a reusable ID. Reports always keep their fresh ID.
    index_id = context_client.comparison_id if open_index and context_client else comparison_id
    chunks = build_chunks(index_id, list(boundary.documents.values()), versions,
                          max_chunks=5000, max_chars=100000)
    by_item = {}
    if context_client is not None and items:
        for item in items:
            sources = [item['instruction'], *item['evidence']]
            sources.extend(e for effect in item['effect_info'] for e in effect['evidence'])
            by_item[item['amendment_id']] = {(e['document_id'], ref) for e in sources for ref in e['source_refs']}
        selected = set().union(*by_item.values())
        chunks = [c for c in chunks if (c.document_id, c.source_ref) in selected or c.role == 'REFERENCE']
        if pack_context_blocks:
            limit = context_client.config.max_chunk_chars
            chunks = split_long_chunks(pack_adjacent_chunks(chunks, limit), limit)
        warnings.append(issue('context', 'RETRIEVAL_SCOPE_LIMITED',
            'Chỉ mục tạm ưu tiên block nguồn của từng chỉ dẫn và có thể thiếu phần tham chiếu.'))
    registry = SourceRegistry(chunks, list(boundary.documents.values()))
    batched = pack_context_blocks and context_client is not None and len(chunks) > context_client.config.max_chunks
    indexed = set()
    index_error = None
    partial_index = {}
    # Fill each batch in order of first use. Source IDs stay unique within the comparison.
    ordered = {}
    item_chunks = {}
    if batched:
        for key, refs in by_item.items():
            selected_chunks = [c for c in chunks if any((c.document_id, ref) in refs for ref in c.source_refs)]
            item_chunks[key] = {c.file_source for c in selected_chunks}
            ordered.update((c.file_source, c) for c in selected_chunks)
        ordered.update((c.file_source, c) for c in chunks)

    def with_index_failure(value, error):
        key = value['amendment_id']
        if batched and item_chunks[key] & indexed and getattr(context_client, 'ready', False):
            partial_index[key] = error
            return ContextBuild(value, [], None)
        return _failure(value, error.code, retry_after=error.retry_after, detail=error.detail)

    def prepare(value):
        nonlocal index_error
        if context_client is None:
            return prepare_index(value, registry, None)
        if index_error is not None:
            return with_index_failure(value, index_error)
        if not indexed or (batched and not item_chunks[value['amendment_id']] <= indexed):
            notify('INDEX', indexed=len(indexed), chunks=len(chunks), batch_done=0)
        if not batched:
            if not indexed:
                prepared = prepare_index(value, registry, context_client)
                if prepared.issues:
                    index_error = RetrievalError(prepared.issues[0]['code'])
                    return prepared
                indexed.update(registry.chunks)
        else:
            needed = item_chunks[value['amendment_id']]
            if not needed:
                return _failure(value, 'INDEX_SOURCE_NOT_AVAILABLE')
            try:
                while not needed <= indexed:
                    # Send this item's missing sources first, then fill remaining capacity.
                    remaining = [key for key in ordered if key not in indexed]
                    remaining.sort(key=lambda key: key not in needed)
                    if before_long_batch is not None:
                        before_long_batch()
                    size = 1 if before_long_batch is not None else min(3, context_client.config.max_chunks)
                    batch = remaining[:size]
                    notify('INDEX', indexed=len(indexed), chunks=len(chunks), batch_done=0)
                    context_client.index_batch([ordered[key] for key in batch])
                    indexed.update(batch)
            except RetrievalError as exc:
                index_error = exc
                return with_index_failure(value, exc)
        return ContextBuild(value, [], None)

    def retrieve(value, diff):
        notify('RETRIEVE', indexed=len(indexed), chunks=len(chunks))
        context = build_context(value, registry, context_client, text_diff=diff, accepted_sources=indexed)
        error = partial_index.get(value['amendment_id'])
        if error is None:
            return context
        partial = _failure(context.amendment, error.code, context.retrieved,
                           retry_after=error.retry_after, detail=error.detail)
        partial.issues.extend(context.issues)
        partial.verified_evidence = context.verified_evidence
        return partial

    if context_provider is not None:
        if context_client is not None:
            raise ValueError('Choose an index client or a read-only context provider')
        prepare = lambda value: context_provider.prepare(value, registry)
        retrieve = lambda value, diff: context_provider.retrieve(value, diff, registry)
        warnings.append(issue('context','PINNED_SOURCE_SCOPE_LIMITED',
            'Chỉ truy xuất chỉ mục đoạn nguồn đã ghim; chưa xác nhận đủ ngữ cảnh toàn văn.'))

    results = []
    model_run = SemanticRun(semantic_model, deadline)
    for step, position in enumerate(analysis_order(items, priority_articles), 1):
        item = items[position]
        check_deadline(deadline)
        if item['applicability'] != 'APPLIES' or not _known_sides(item):
            results.append({'amendment': item, 'text_diff': None, 'semantic_diff': None, 'scoring': None})
            continue
        if item['operation'] in {'ADD','REPEAL'}:
            if max(len(item['before_text'] or ''),len(item['after_text'] or '')) <= max_chars:
                diff = diffs[item['amendment_id']]
            else:
                diff=None
                warnings.append(issue('text_diff','DEMO_UNIT_TOO_LONG','Đơn vị vượt giới hạn demo; giữ thao tác chưa tính diff.'))
            results.append({'amendment': item, 'text_diff': diff, 'semantic_diff': None, 'scoring': None})
            continue
        if max(len(item['before_text']), len(item['after_text'])) > max_chars:
            warnings.append({'stage': 'text_diff', 'code': 'DEMO_UNIT_TOO_LONG',
                             'message': 'Đơn vị sửa đổi vượt giới hạn độ dài của demo; chưa tính diff để tránh xử lý kéo dài.',
                             'amendment_id': item['amendment_id']})
            results.append({'amendment': item, 'text_diff': None, 'semantic_diff': None, 'scoring': None})
            continue
        notify('CONTEXT', step=step, total=len(items))
        context, text, semantic = run_semantic_stage(item,
            context_prepare=prepare,
            context_work=retrieve,
            text_diff=lambda row: diffs[row['amendment_id']],
            semantic_diff=lambda enriched, diff: detect_semantic_changes(
                enriched, diff, review_is_context_only=(
                    item['amendment_id'] in context_only_review_ids
                    and enriched['review_reason'] == item['review_reason'])))
        validate_amendment(context.amendment, boundary.documents, boundary.clauses)
        result = {'amendment': context.amendment, 'text_diff': text, 'semantic_diff': semantic, 'scoring': None}
        if context_sink is not None:
            context_sink(context, text, registry)
        warnings.extend(context.issues)
        results.append(result)
    # Spend model budget in priority order, then restore canonical report order.
    notify('MEANING')
    model_run.analyze_rows(results, boundary.documents, warnings)
    notify('SCORING')
    for row in results:
        semantic = row['semantic_diff']
        row['scoring'] = score_changes(semantic) if semantic is not None else None
        validate_sources(row, boundary.documents)
    if graph_sink is not None and indexed:
        notify('GRAPH')
        graph_sink(SourceRegistry([chunk for key, chunk in registry.chunks.items() if key in indexed],
                                  list(registry.documents.values())))
    if priority_articles:
        order = {item['amendment_id']: index for index, item in enumerate(items)}
        results.sort(key=lambda row: order[row['amendment']['amendment_id']])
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
