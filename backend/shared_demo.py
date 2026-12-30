"""Team demo: one backend owns credentials; browsers never call LightRAG directly."""
import argparse
import asyncio
from collections import OrderedDict
import json
from contextlib import asynccontextmanager
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
import logging
import os
import re
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic
from typing import Annotated
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from backend.request_guard import LocalRequestGuard, loopback
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field

from . import demo
from .app.context.version_history import VersionHistory
from .s_analysis_api import add_analysis_routes
from .main import DEADLINE_SECONDS, _save_upload
from .app.change_analysis.semantic_provider import SemanticModel
from .app.pipeline import PipelineInputError, parse_documents
from .app.document_processing.document_number import normalize_document_number
from .app.document_processing.target_lookup import CIVIL_CATALOG_REL, base_identity, discover_targets, load_catalog
from .app.document_processing.parser.legal_structure_parser import read_docx_blocks
from .app.config import LightRAGConfig
from .app.context.corpus_ingest import query_indexed_corpus, discover_docx, catalog_document_ids
from .app.context.corpus_snapshot import BindingVerifier, capture_binding, require_binding, verify_manifest_binding
from .app.context.document_graph import CATALOG_PATH, CORPUS_DIR
from .app.context.corpus_document_graph import GRAPH_FILENAME, RUN_DIRECTORY
from .app.context.document_graph_view import DocumentGraphView
from .app.context.related_provisions import dependent_articles
from .app.context.owned_server import read_provider_env
from .app.context.semantic_neighbors import find_semantic_neighbors, status as semantic_b_status
from .app.context.shared_service import SharedContextService
from .app.change_analysis.llm_semantic import semantic_progress
from .app.analysis_progress import session, listener
from .app.context.lightrag_client import MAX_QUERY_CHARS, RetrievalError
from .app.context.provider_settings import check_custom, check_groq_jina

ROOT = Path(__file__).resolve().parents[1]
MESSAGES = {
    'REAL_SERVICE_CONFIGURATION_REQUIRED': 'Máy chủ chưa cấu hình đủ provider/model. Người dùng không cần nhập key.',
    'DEMO_BUSY': 'Máy chủ đang xử lý một lượt khác; vui lòng thử lại sau.',
    'INDEX_NOT_READY': 'Kho chưa index thành công; chưa thể truy xuất.',
    'CORPUS_RESTART_REQUIRED': 'Lượt index trước chưa hoàn tất hoặc đã lỗi. Quản trị kiểm tra dịch vụ, rồi khởi động lại demo để tạo kho riêng mới.',
    'SERVER_RESERVED': 'Kho DOCX đang được kiểm tra hoặc truy xuất. Hãy thử lại sau.',
    'CORPUS_MANIFEST_NOT_READY': 'Chỉ mục DOCX đã cấu hình chưa sẵn sàng hoặc sai workspace.',
    'RESUME_LEDGER_MANIFEST_MISMATCH': 'Lô đã nạp không khớp với danh mục nguồn DOCX.',
    'RETRIEVAL_SOURCE_MISMATCH': 'Không đối chiếu được kết quả với file và nguyên văn trong kho.',
    'CORPUS_BINDING_REQUIRED': 'Chưa có thông tin snapshot chung. Cần dựng lại đồ thị và manifest lập chỉ mục có danh mục CSV.',
    'CORPUS_SNAPSHOT_MISMATCH': 'CSV hoặc DOCX đã thay đổi so với snapshot. Cần dựng lại đồ thị và lập chỉ mục cùng bộ dữ liệu.',
    'CORPUS_INDEX_SCOPE_MISMATCH': 'Danh sách văn bản trong chỉ mục không khớp với danh mục CSV và DOCX hiện tại.',
    'DOCUMENT_NOT_IN_INDEX_SCOPE': 'Văn bản này chưa có đoạn nguồn trong chỉ mục mẫu.',
    'RETRIEVAL_SOURCE_REJECTED': 'Không xác minh được nguồn trả về; không sử dụng kết quả.',
    'EVIDENCE_NOT_RETAINED': 'Đoạn nguồn đã hết phiên lưu; hãy truy xuất lại.',
    'INDEX_FAILED': 'Index thất bại. Quản trị kiểm tra provider, quota/billing và cấu hình model.',
    'RETRIEVAL_PROVIDER_RATE_LIMIT_WAIT': 'Thời gian chờ ngân sách Groq vượt thời hạn truy vấn.',
    'RETRIEVAL_PROVIDER_RATE_LIMITED': 'Groq báo chạm hạn mức khi truy vấn.',
    'RETRIEVAL_PROVIDER_DAILY_LIMIT': 'Groq đã hết hạn mức trong ngày.',
    'RETRIEVAL_PROVIDER_TIMEOUT': 'Hết thời gian chờ Groq trả kết quả.',
    'RETRIEVAL_PROVIDER_INPUT_TOO_LARGE': 'Yêu cầu truy vấn vượt ngân sách token đã cấu hình.',
    'RETRIEVAL_HTTP_ERROR': 'Dịch vụ truy xuất từ chối hoặc chưa xử lý được yêu cầu.',
    'RETRIEVAL_EMPTY': 'Không nhận được bằng chứng; chưa thể kết luận nội dung pháp luật.',
}


class QueryInput(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)


def _inspect_upload(upload, document_id, role, inspect):
    deadline = monotonic() + DEADLINE_SECONDS
    try:
        with TemporaryDirectory(prefix='POCS_target_lookup_') as tmp:
            path = Path(tmp)
            item = _save_upload(upload, path, 0, document_id, role, [0], deadline)
            parsed, = parse_documents([item], path, deadline)
            return inspect(parsed)
    except PipelineInputError as exc:
        raise HTTPException(422, detail=dict(code=exc.code, message=str(exc))) from None
    except TimeoutError:
        raise HTTPException(504, detail=dict(code='PROCESSING_TIMEOUT',
                            message='Hết thời gian đọc văn bản.')) from None
    finally:
        upload.file.close()


def create_app(*, settings=None, runtime=None, service=None, document_graph_path=None, semantic_graph_cases=None, knowledge_results=None,
               indexed_corpus=None, snapshot_root=None, indexed_catalog=None, corpus_reader=None, impact_model=None, analysis_store_path=None,
               lookup_cache_path=None):
    snapshot_root = Path(snapshot_root or ROOT)
    snapshot_catalog = Path(indexed_catalog or snapshot_root / CATALOG_PATH)
    binding_verifier = BindingVerifier()
    service = service or SharedContextService(ROOT, runtime or ROOT / 'runtime/lightrag/shared',
        read_provider_env(os.getenv('POCS_PROVIDER_ENV_FILE')) if settings is None else settings)
    semantic_mode = getattr(getattr(service, 'semantic_model', None), 'mode', 'LOCAL_BASELINE')

    if impact_model is None:
        env = getattr(service, 'settings', settings) or {}
        impact_settings = {key.replace('POCS_INDIRECT_', 'POCS_SEMANTIC_', 1): value
                           for key, value in env.items() if key.startswith('POCS_INDIRECT_')}
        impact_model = SemanticModel.from_settings(impact_settings)

    lookup_state = 'ON_DEMAND' if lookup_cache_path is None else 'WARMING'

    def preload():
        nonlocal lookup_state
        started = monotonic()
        logger = logging.getLogger('uvicorn.error')
        directory = ROOT / CORPUS_DIR
        try:
            binding_verifier.restore(directory, lookup_cache_path)
            warm_lookup()
        except Exception:
            lookup_state = 'RETRY_ON_DEMAND'
            logger.warning('V1 lookup preload failed. Lookup will retry on demand.')
            return
        lookup_state = 'READY'
        logger.info('V1 lookup ready in %.2f s', monotonic() - started)
        try:
            binding_verifier.save(directory, lookup_cache_path)
        except OSError:
            logger.warning('V1 lookup cache could not be saved. Using memory only.')

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(asyncio.to_thread(preload)) if lookup_cache_path is not None else None
        try:
            yield
        finally:
            if task is not None:
                await task
            codes = service.close()
            if codes:
                logging.getLogger(__name__).warning('Shared demo cleanup pending: %s', codes)

    app = FastAPI(title='pocs Shared Context Demo', lifespan=lifespan)
    app.add_middleware(LocalRequestGuard, max_body_bytes=demo.MAX_TOTAL_BYTES + 1024 * 1024)
    app.state.context_service = service
    if isinstance(service, SharedContextService):
        def article_priority(number, digest):
            graph = graph_for_impact()
            return dependent_articles(graph, snapshot_root, number, digest) if graph is not None else ()

        service.article_priority = article_priority
    app.state.analysis_runner = lambda parsed, comparison_id, deadline, **kwargs: service.compare(
        parsed, comparison_id, deadline, **({"catalog": lambda: catalog().values()} | kwargs))

    active_progress = {}
    progress_lock = Lock()

    @app.middleware('http')
    async def comparison_progress(request: Request, call_next):
        token = request.headers.get('X-POCS-Progress-ID', '')
        is_comparison = (request.url.path == '/api/compare' or
                         (request.url.path.startswith('/api/demo/analyses/') and '/targets/' in request.url.path))
        if request.method != 'POST' or not is_comparison or not re.fullmatch(r'[0-9a-f]{32}', token):
            return await call_next(request)
        with progress_lock:
            if token in active_progress:
                return Response(status_code=409)
            record = {'phase': 'PREPARING'}
            active_progress[token] = record

        def update(**counts):
            with progress_lock:
                if active_progress.get(token) is record:
                    record.update(phase='SEMANTIC', **counts)

        # Legacy clients receive counts only. Require a second per-tab
        # capability on both POST and GET before returning source text.
        key = request.headers.get('X-POCS-Session', '')
        if not re.fullmatch('[0-9a-f]{32}', key):
            key = None

        def stage(phase, **data):
            with progress_lock:
                if active_progress.get(token) is record:
                    record.update(phase=phase, **data)

        if key:
            with progress_lock:
                record['_session'] = key
        scope = session.set(key)
        hook = listener.set(stage if key else None)
        context = semantic_progress.set(update)
        try:
            return await call_next(request)
        finally:
            listener.reset(hook)
            session.reset(scope)
            semantic_progress.reset(context)
            with progress_lock:
                active_progress.pop(token, None)

    @app.get('/api/demo/semantic-progress/{token}')
    def read_semantic_progress(token: str, response: Response, request: Request):
        response.headers['Cache-Control'] = 'no-store'
        with progress_lock:
            result = dict(active_progress.get(token, {'phase': 'INACTIVE'}))
            key = result.pop('_session', None)
            if key and request.headers.get('X-POCS-Session') != key:
                return {'phase': 'INACTIVE'}
            if request.headers.get('X-POCS-Preview') == 'received':
                result.pop('preview', None)
            return result

    # Reuse upload/validation and sample/static routes. Shared health/config/index
    # are explicit overrides; the old local-rules demo remains unchanged.
    app.router.routes.extend(r for r in demo.app.router.routes
        if getattr(r, 'path', '') not in ('/', '/health', '/api/demo/config', '/openapi.json', '/docs', '/docs/oauth2-redirect', '/redoc'))

    graph_path = document_graph_path or ROOT / RUN_DIRECTORY / GRAPH_FILENAME
    history_lock = Lock()

    @lru_cache(maxsize=1)
    def load_history(revision):
        # VersionHistory uses only direct amendment edges. Opening the semantic
        # view here would reparse DOCX evidence unrelated to the uploaded S.
        data = json.loads(graph_path.read_text(encoding='utf-8'))
        binding = data.get('corpus_binding')
        if binding is None:
            return None, None
        nodes = {node['id']: node for node in data['nodes']}
        if len(nodes) != len(data['nodes']):
            raise ValueError('Duplicate graph node ID')
        for edge in data['edges']:
            if edge['relation'] != 'SEMANTIC' and (
                    edge['source_id'] not in nodes or edge['target_id'] not in nodes):
                raise ValueError('Graph edge has an unknown endpoint')
        return binding, VersionHistory(nodes, data['edges'])

    def graph_revision(path=graph_path):
        info = path.stat()
        return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_ino, info.st_dev

    def document_version_history():
        try:
            with history_lock:
                revision = graph_revision()
                binding, history = load_history(revision)
            if binding is None:
                return None
            require_binding(binding, binding_verifier.current(snapshot_root / CORPUS_DIR, snapshot_catalog))
            return history if graph_revision() == revision else None
        except (OSError, TypeError, KeyError, ValueError, AttributeError):
            # Same fallback as graph_for_impact: never use unverified history.
            return None

    app.state.scope_root = snapshot_root
    app.state.version_history = document_version_history

    @app.get('/')
    def index():
        html = (ROOT / 'frontend/public/index.html').read_text(encoding='utf-8')
        return HTMLResponse(html.replace('</head>', '<script type="module" src="/assets/pages/shared.js"></script></head>'))

    @app.get('/health')
    def health():
        return dict(api='ok', mode='SHARED_CONTEXT', provider_configured=service.configured,
                    lookup_preload=lookup_state,
                    graph_artifact='PRESENT' if graph_path.is_file() else 'MISSING',
                    corpus_state='ATTACHED' if indexed_corpus is not None else service.status()['state'],
                    semantic_mode=semantic_mode)

    @app.get('/api/demo/config')
    def config():
        return {**demo.demo_config(), 'mode': 'SHARED_CONTEXT', 'lightrag_enabled': True,
                'provider_configured': service.configured, 'model_selected': semantic_mode == 'LLM_LIVE',
                'semantic_mode': semantic_mode, 'server_key_required_in_browser': False,
                'semantic_progress_enabled': True,
                'target_lookup_enabled': True, 's_analysis_enabled': True,
                'indexed_docx_enabled': indexed_corpus is not None or corpus_reader is not None,
                'graph_retrieval_enabled': corpus_reader is not None,
                'semantic_b_enabled': True, 'semantic_b_retrieval_enabled': corpus_reader is not None or indexed_corpus is not None}

    def failure(exc):
        return HTTPException(409 if exc.code in ('DEMO_BUSY', 'CORPUS_RESTART_REQUIRED', 'SERVER_RESERVED') else 503,
            detail=dict(code=exc.code, message=MESSAGES.get(exc.code, 'Truy xuất chưa thành công; không kết luận không có thay đổi.')))

    catalog_files = (ROOT / CIVIL_CATALOG_REL, ROOT / 'data/manifest.csv')
    catalog_lock = Lock()
    catalog_revision = None
    catalog_entries = {}

    def revision():
        result = []
        for path in catalog_files:
            try:
                info = path.stat()
                result.append((info.st_mtime_ns, info.st_size, info.st_ino, info.st_ctime_ns))
            except FileNotFoundError:
                result.append(None)
        return tuple(result)

    def catalog():
        nonlocal catalog_revision, catalog_entries
        with catalog_lock:
            current = revision()
            if catalog_revision != current:
                try:
                    items = load_catalog(ROOT, digest_reader=binding_verifier.digest)
                except ValueError as exc:
                    if str(exc) != 'CORPUS_CHANGED_DURING_READ':
                        raise
                    raise HTTPException(503, detail=dict(code='V1_CATALOG_CHANGED',
                                        message='Kho DOCX đang cập nhật. Hãy tìm lại văn bản gốc.')) from None
                entries = {item.id: item for item in items}
                if current != revision():
                    raise HTTPException(503, detail=dict(code='V1_CATALOG_CHANGED',
                                        message='Danh mục V1 đang cập nhật. Hãy tìm lại văn bản gốc.'))
                catalog_revision, catalog_entries = current, entries
            return catalog_entries

    def decorate_lookup(lookup):
        if corpus_reader is not None:
            versions = {chunk.version for chunk in corpus_reader.registry.chunks.values()}
            entries = catalog()
            for target in lookup['targets']:
                for candidate in target['candidates']:
                    entry = entries.get(candidate['id'])
                    candidate['index_snapshot_match'] = bool(entry and entry.digest in versions)
        return lookup

    @app.post('/api/demo/targets')
    def targets(doc_s: Annotated[UploadFile, File()]):
        return _inspect_upload(doc_s, 's', 'AMENDMENT',
                               lambda parsed: decorate_lookup(discover_targets(parsed, catalog().values())))

    allowed_catalog_roots = {(ROOT / 'data').resolve(), (snapshot_root / 'data').resolve()}

    def verified_candidate(candidate_id):
        nonlocal catalog_revision
        entries = catalog()
        entry = entries.get(candidate_id)
        if entry is not None:
            try:
                path = entry.path.resolve(strict=True)
                payload = None
                if any(path.is_relative_to(data_root) for data_root in allowed_catalog_roots):
                    with path.open('rb') as src:
                        data = src.read(demo.MAX_FILE_BYTES + 1)
                    if len(data) <= demo.MAX_FILE_BYTES:
                        payload = data
            except OSError:
                payload = None
            if payload is not None and sha256(payload).hexdigest() == entry.digest:
                return entry, path, payload
            with catalog_lock:
                if catalog_entries is entries:
                    catalog_revision = None
        raise HTTPException(404, detail=dict(code='V1_CANDIDATE_UNAVAILABLE',
                            message='Phiên bản đã chọn đã đổi hoặc không còn trong kho. Hãy tìm lại V1.'))

    @app.get('/api/demo/targets/candidates/{candidate_id}')
    def candidate_file(candidate_id: str):
        entry, path, payload = verified_candidate(candidate_id)
        media_type = ('application/pdf' if path.suffix.lower() == '.pdf'
                      else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        return Response(payload, media_type=media_type, headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(entry.path.name, safe=''),
            'Cache-Control': 'no-store',
        })

    @app.get('/api/demo/targets/candidates/{candidate_id}/preview')
    def candidate_preview(candidate_id: str, response: Response):
        response.headers['Cache-Control'] = 'no-store'
        entry, path, payload = verified_candidate(candidate_id)
        try:
            if path.suffix.lower() == '.pdf':
                import fitz
                with fitz.open(stream=payload, filetype='pdf') as document:
                    if document.needs_pass or document.page_count > 100:
                        raise ValueError('PDF preview limit')
                    blocks = [{'kind': 'PARAGRAPH', 'text': page.get_text()} for page in document]
                warnings = []
            else:
                blocks, warnings = read_docx_blocks(BytesIO(payload))
            if not any(block['text'].strip() for block in blocks):
                raise ValueError('Empty text')
        except Exception:
            # The catalog identity and file digest were checked before attempting
            # presentation. Selection still uses the normal verified file endpoint.
            return dict(filename=entry.path.name, number=entry.number, preview_available=False,
                        blocks=[], warnings=[], code='V1_PREVIEW_UNAVAILABLE',
                        message='Không đọc được nội dung xem trước. Có thể chọn bản trong kho để đối chiếu nếu đã xác nhận phiên bản.')
        preview, left = [], 80_000
        for block in blocks[:1000]:
            text = block['text']
            preview.append({**block, 'text': text[:left]})
            left -= min(left, len(text))
            if not left:
                break
        return dict(filename=entry.path.name, number=entry.number, preview_available=True,
                    blocks=preview, warnings=warnings,
                    preview_truncated=len(preview) < len(blocks) or len(preview[-1]['text']) < len(blocks[len(preview)-1]['text']))

    @app.post('/api/demo/targets/verify-v1')
    def verify_v1(doc_v1: Annotated[UploadFile, File()], document_number: Annotated[str, Form()]):
        try:
            expected = normalize_document_number(document_number)
        except ValueError:
            raise HTTPException(422, detail=dict(code='INVALID_TARGET_NUMBER',
                                message='Số hiệu đích không hợp lệ.')) from None
        actual = _inspect_upload(doc_v1, 'v1', 'BASE', lambda parsed: base_identity(parsed, lambda: catalog().values()))
        if actual != expected:
            message = (f'File có số hiệu {actual}, đích yêu cầu {expected}.' if actual
                       else f'Chưa xác minh được số hiệu của file. Hãy bổ sung bản có số hiệu {expected}.')
            raise HTTPException(422, detail=dict(code='V1_IDENTITY_MISMATCH', message=message))
        return dict(document_number=actual)

    graph_lock = Lock()
    graph_files = [graph_path] + ([semantic_graph_cases] if semantic_graph_cases else [])
    if knowledge_results is not None:
        graph_files.extend(knowledge_results / name for name in
                           ('attribute-index.json', 'relations.json', 'nodes.json', 'attributes.jsonl'))

    def artifact_revision():
        versions = []
        for path in graph_files:
            try:
                versions.append(graph_revision(path))
            except FileNotFoundError:
                versions.append(None)
        return tuple(versions)

    cached_revision = cached_graph = None

    def require_document_graph():
        nonlocal cached_revision, cached_graph
        try:
            # Publish only after verifying the DOCX. A failed first load may
            # have skipped semantic edges while a source file was unavailable.
            with graph_lock:
                revision = artifact_revision()
                graph = cached_graph if revision == cached_revision else None
                if graph is None:
                    graph = DocumentGraphView(graph_path, semantic_path=semantic_graph_cases,
                                              root=snapshot_root, knowledge_results=knowledge_results)
                if graph.corpus_binding is None:
                    graph.summary['snapshot_status'] = 'UNVERIFIED'
                    graph.summary['corpus_snapshot_id'] = None
                else:
                    try:
                        current = binding_verifier.current(snapshot_root / CORPUS_DIR, snapshot_catalog)
                    except OSError:
                        raise ValueError('CORPUS_SNAPSHOT_MISMATCH') from None
                    require_binding(graph.corpus_binding, current)
                    graph.summary['snapshot_status'] = 'MATCHED'
                    graph.summary['corpus_snapshot_id'] = graph.corpus_binding['snapshot_id']
                if revision != artifact_revision():
                    raise ValueError('Graph changed during verification')
                cached_revision, cached_graph = revision, graph
                return graph
        except FileNotFoundError:
            raise HTTPException(503, detail=dict(code='DOCUMENT_GRAPH_NOT_BUILT',
                                message='Chưa dựng đồ thị. Chạy python -m backend.document_graph_cli --mode corpus, rồi khởi động demo với --document-graph-file.')) from None
        except ValueError as exc:
            if str(exc).startswith('CORPUS_'):
                raise failure(RetrievalError(str(exc))) from None
            raise HTTPException(503, detail=dict(code='DOCUMENT_GRAPH_INVALID',
                                message='Không đọc được dữ liệu đồ thị.')) from None
        except (OSError, TypeError, KeyError, AttributeError, IndexError):
            raise HTTPException(503, detail=dict(code='DOCUMENT_GRAPH_INVALID',
                                message='Không đọc được dữ liệu đồ thị.')) from None

    def graph_for_impact():
        try:
            graph = require_document_graph()
            return graph if graph.corpus_binding is not None else None
        except HTTPException:
            return None

    indexed_b_cache = OrderedDict()

    def semantic_b(number, comparison, amendment_id):
        try:
            graph = require_document_graph()
            if corpus_reader is not None:
                require_binding(graph.corpus_binding, corpus_reader.binding)
                corpus_reader.verify()
        except (HTTPException, ValueError, RetrievalError) as exc:
            issue = (exc.detail.get('code', 'DOCUMENT_GRAPH_INVALID') if isinstance(exc, HTTPException)
                     else exc.code if isinstance(exc, RetrievalError) else 'CORPUS_SNAPSHOT_MISMATCH')
            return semantic_b_status('UNAVAILABLE', issue=issue, amendment_id=amendment_id)
        if indexed_corpus is not None and corpus_reader is None:
            def query_snapshot(query, deadline):
                return query_indexed_corpus(*indexed_corpus, query, catalog=snapshot_catalog,
                                            expected_binding=graph.corpus_binding,
                                            repo_root=snapshot_root, deadline=deadline, query_cache=indexed_b_cache)
            return find_semantic_neighbors(None, number, comparison, graph, amendment_id,
                                           corpus_query=query_snapshot)
        cached = comparison.get('semantic_b_search', {})
        if (cached.get('amendment_id') == amendment_id
                and cached.get('corpus_snapshot_id') == (graph.corpus_binding or {}).get('snapshot_id')
                and cached.get('state') in ('CANDIDATES', 'NO_CANDIDATE')):
            return cached
        return find_semantic_neighbors(corpus_reader, number, comparison, graph, amendment_id)

    warm_lookup = add_analysis_routes(app, catalog, _inspect_upload, service.context, graph_for_impact, decorate_lookup,
                        snapshot_root=snapshot_root, impact_model=impact_model,
                         direct_model=getattr(service, 'semantic_model', None),
                        semantic_b=semantic_b,
                        analysis_store_path=analysis_store_path or (Path(runtime) if runtime else snapshot_root / "runtime/analyses") / "analysis.sqlite3")

    def integration_status():
        graph = require_document_graph()
        result = dict(graph.summary, index_status='NOT_ATTACHED', integration_status='GRAPH_ONLY')
        if graph.corpus_binding is None:
            result['integration_status'] = 'UNVERIFIED'
        if corpus_reader is not None:
            try:
                status = corpus_reader.status()
                require_binding(graph.corpus_binding, corpus_reader.binding)
                result.update(index_status=status['state'], integration_status='MATCHED_FOR_SCOPE',
                              index_scope=status['index_scope'], full_corpus_indexed=False)
            except (RetrievalError, ValueError) as exc:
                result.update(index_status='UNVERIFIED', integration_status='MISMATCH',
                              issue=exc.code if isinstance(exc,RetrievalError) else str(exc))
        elif indexed_corpus is not None:
            corpus_root, manifest_path, _ = indexed_corpus
            try:
                manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
                current = capture_binding(corpus_root, snapshot_catalog)
                require_binding(graph.corpus_binding, current)
                verify_manifest_binding(manifest, current, discover_docx(corpus_root),
                                        catalog_document_ids(corpus_root, snapshot_catalog, repo_root=snapshot_root))
                result['index_status'] = manifest.get('state', 'UNKNOWN')
                result['integration_status'] = ('MATCHED' if manifest.get('state') == 'READY'
                                                else 'INDEX_NOT_READY')
            except (OSError, ValueError, KeyError, TypeError) as exc:
                result.update(integration_status='MISMATCH', index_status='UNVERIFIED',
                              issue=str(exc) if isinstance(exc, ValueError) else 'CORPUS_BINDING_REQUIRED')
        return result

    @app.get('/api/demo/integration')
    def integration():
        return integration_status()

    @app.get('/api/demo/document-graph/overview')
    def document_graph_overview():
        graph = require_document_graph()
        return Response(graph.overview_json, media_type='application/json',
                        headers={'Cache-Control': 'private, no-cache'})

    @app.get('/api/demo/document-graph/attributes')
    def document_graph_attributes(
        node_id: Annotated[str, Query(min_length=1, max_length=240)],
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=40)] = 12,
    ):
        graph = require_document_graph()
        if node_id not in graph.nodes:
            raise HTTPException(404, detail=dict(code='DOCUMENT_GRAPH_NODE_NOT_FOUND',
                                                 message='Văn bản không có trong đồ thị.'))
        if graph.knowledge is None:
            return dict(status='NOT_LOADED', items=[], total=0)
        return graph.knowledge.attributes(node_id, offset, limit)

    @app.get('/api/demo/document-graph')
    def browse_document_graph(
        q: Annotated[str | None, Query(max_length=240)] = None,
        node_id: Annotated[str | None, Query(max_length=240)] = None,
        offset: Annotated[int, Query(ge=0)] = 0,
        limit: Annotated[int, Query(ge=1, le=40)] = 12,
        relations: Annotated[str | None, Query(max_length=100)] = None,
    ):
        graph = require_document_graph()
        if q is not None:
            return {**graph.summary, **graph.search(q, offset, limit)}
        selected = node_id if node_id is not None else graph.default_id
        if selected is None:
            return {**graph.summary, 'node': None, 'edges': [], 'neighbors': [], 'total': 0}
        if selected not in graph.nodes:
            raise HTTPException(404, detail=dict(code='DOCUMENT_GRAPH_NODE_NOT_FOUND',
                                message='Văn bản không có trong đồ thị.'))
        allowed = None if relations is None else set(relations.split(','))
        result = {**graph.summary, **graph.selection(selected, offset, limit, relations=allowed)}
        if corpus_reader is not None:
            result['retrieval_coverage'] = corpus_reader.coverage(selected)
        return result

    class GraphQueryInput(BaseModel):
        node_id: str = Field(min_length=1, max_length=240)
        query: str = Field(min_length=1, max_length=1000)

    @app.post('/api/demo/document-graph/retrieve')
    def graph_retrieve(body: GraphQueryInput):
        if corpus_reader is None:
            raise HTTPException(503, detail=dict(code='CORPUS_READER_NOT_ATTACHED', message='Chưa gắn chỉ mục truy xuất.'))
        graph = require_document_graph()
        if body.node_id not in graph.nodes:
            raise HTTPException(404, detail=dict(code='DOCUMENT_GRAPH_NODE_NOT_FOUND', message='Không có nút này.'))
        try:
            require_binding(graph.corpus_binding, corpus_reader.binding)
            return corpus_reader.search(body.query, body.node_id)
        except ValueError:
            raise failure(RetrievalError('CORPUS_SNAPSHOT_MISMATCH')) from None
        except RetrievalError as exc:
            raise failure(exc) from None

    @app.get('/api/demo/corpus/evidence/{evidence_id}')
    def corpus_evidence(evidence_id: str):
        if corpus_reader is None:
            raise HTTPException(503, detail=dict(code='CORPUS_READER_NOT_ATTACHED', message='Chưa gắn chỉ mục.'))
        try:
            return corpus_reader.evidence(evidence_id)
        except RetrievalError as exc:
            raise failure(exc) from None

    @app.get('/api/demo/corpus')
    def corpus():
        if corpus_reader is not None:
            try:
                return corpus_reader.status()
            except RetrievalError as exc:
                raise failure(exc) from None
        if indexed_corpus is not None:
            return dict(state='ATTACHED', source_kind='INDEXED_DOCX', sources={}, issues=[])
        return service.status()

    @app.post('/api/demo/corpus/index', status_code=202)
    def index_corpus():
        if indexed_corpus is not None or corpus_reader is not None:
            raise HTTPException(409, detail=dict(code='CORPUS_READ_ONLY',
                                message='Chỉ mục DOCX do quản trị nạp trước.'))
        try:
            return service.start_corpus()
        except RetrievalError as exc:
            raise failure(exc) from None

    @app.post('/api/demo/corpus/query')
    def query(body: QueryInput):
        if not body.query.strip():
            raise HTTPException(422, detail=dict(code='QUERY_INVALID', message='Cần nhập câu hỏi.'))
        try:
            if corpus_reader is not None:
                graph = require_document_graph()
                require_binding(graph.corpus_binding, corpus_reader.binding)
                return corpus_reader.search(body.query)
            if indexed_corpus is not None:
                graph = require_document_graph()
                if graph.corpus_binding is None:
                    raise RetrievalError('CORPUS_BINDING_REQUIRED')
                return query_indexed_corpus(*indexed_corpus, body.query.strip(),
                                            catalog=snapshot_catalog, expected_binding=graph.corpus_binding, repo_root=snapshot_root)
            return service.query(body.query.strip())
        except ValueError:
            raise failure(RetrievalError('CORPUS_SNAPSHOT_MISMATCH')) from None
        except RetrievalError as exc:
            raise failure(exc) from None

    @app.get('/api/demo/contexts/{comparison_id}')
    def comparison_context(comparison_id: str):
        value = service.context(comparison_id)
        if value is None:
            raise HTTPException(404, detail=dict(code='CONTEXT_NOT_RETAINED', message='Không còn context trong bộ nhớ demo (giữ tối đa 10 lượt).'))
        return value

    return app


LOOKUP_CACHE = ROOT / "runtime" / "v1-docx-digests.cache"
app = create_app(lookup_cache_path=LOOKUP_CACHE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--provider-env-file', type=Path)
    parser.add_argument('--analysis-store', type=Path, default=ROOT / 'runtime/analyses/analysis.sqlite3')
    parser.add_argument('--runtime-dir', type=Path, help='Local working files and rate-control diagnostics')
    parser.add_argument('--document-graph-file', type=Path)
    parser.add_argument('--knowledge-results', type=Path, help='Directory produced by the civil semantic CLI')
    parser.add_argument('--semantic-graph-cases', type=Path, help='cases.json from the civil semantic CLI')
    parser.add_argument('--indexed-corpus-root', type=Path)
    parser.add_argument('--indexed-corpus-manifest', type=Path)
    parser.add_argument('--indexed-corpus-catalog', type=Path, help='CSV used to build the attached index')
    parser.add_argument('--check-providers', action='store_true',
                        help='Run two small provider requests (groq-jina or custom) without starting the web server')
    args = parser.parse_args()
    if not loopback(args.host):
        parser.error('The demo can only bind to a loopback address.')
    indexed_corpus = None
    if args.indexed_corpus_root or args.indexed_corpus_manifest:
        if not (args.indexed_corpus_root and args.indexed_corpus_manifest):
            parser.error('Pass both --indexed-corpus-root and --indexed-corpus-manifest')
        try:
            indexed_corpus = (args.indexed_corpus_root.resolve(strict=True),
                              args.indexed_corpus_manifest.resolve(strict=True), LightRAGConfig.from_env())
        except (KeyError, ValueError, OSError):
            parser.error('Invalid paths or POCS_LIGHTRAG configuration for indexed DOCX')
    try:
        settings = read_provider_env(args.provider_env_file)
    except (ValueError, OSError):
        parser.error('Cannot read provider configuration')
    if args.check_providers:
        if args.provider_env_file is None:
            parser.error('--check-providers requires --provider-env-file')
        try:
            check = check_custom if settings.get('LEGAL_AI_PROVIDER') == 'custom' else check_groq_jina
            result = check(settings)
        except RetrievalError as exc:
            print(json.dumps({'status': exc.code}))
            return 1
        print(json.dumps(result))
        return int(any(probe['status'] not in ('OK', 'NOT_CHECKED') for probe in result.values()))
    if os.name == 'nt' and not shutil.which('docker'):
        location = Path(os.getenv('LOCALAPPDATA', '')) / 'Programs/DockerDesktop/resources/bin'
        if (location / 'docker.exe').exists():
            os.environ['PATH'] = str(location) + os.pathsep + os.environ.get('PATH', '')
    import uvicorn
    uvicorn.run(create_app(settings=settings, runtime=args.runtime_dir, lookup_cache_path=LOOKUP_CACHE, document_graph_path=args.document_graph_file,
                           semantic_graph_cases=args.semantic_graph_cases, knowledge_results=args.knowledge_results, indexed_corpus=indexed_corpus,
                           indexed_catalog=args.indexed_corpus_catalog, analysis_store_path=args.analysis_store),
                host=args.host, port=args.port, workers=1, proxy_headers=False)


if __name__ == '__main__':
    raise SystemExit(main())
