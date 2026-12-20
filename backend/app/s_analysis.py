"""Process-local S reports built from source discovery and validated pair reports."""
from contextlib import contextmanager
from dataclasses import dataclass, field, fields
from hashlib import sha256
import json
from threading import Lock
from time import monotonic, time
import sqlite3
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

from .change_analysis.direct_conclusion import direct_report
from .context.version_history import version_warnings
from .s_scope import scope_warnings
from .schemas.report_validation import validate_report
from .schemas.s_report_validation import SReportValidationError, validate_s_report


def source_binding(document, digest, source=None):
    return {
        **document.identity(),
        'source_identity': f'sha256:{digest}',
        'version_id': f'sha256:{digest}',
        'content_sha256': digest,
        'source_url': source if source and source.startswith('https://') else None,
    }


def instruction_id(instruction):
    return 's:' + '+'.join(instruction['source_refs'])


@dataclass
class Analysis:
    amendment_document: dict
    catalog_snapshot_id: str
    catalog_count: int
    lookup: dict
    effects: list
    scope_check: dict | None = None
    version_check: dict | None = None
    analysis_id: str = field(default_factory=lambda: uuid4().hex)
    touched: float = field(default_factory=monotonic)
    lock: Lock = field(default_factory=Lock)
    comparisons: dict = field(default_factory=dict)
    attempt_errors: dict = field(default_factory=dict)
    indirect: dict = field(default_factory=dict)
    related_reviews: dict = field(default_factory=dict)
    related_conclusion: dict | None = None
    direct_conclusion: dict | None = None
    review_decisions: dict = field(default_factory=dict)

    def set_review_decision(self, claim_id, comparison_id, status):
        for comparison in self.comparisons.values():
            summary = comparison.get('direct_conclusion') or {}
            if (comparison['report']['comparison_id'] == comparison_id
                    and any(claim['claim_id'] == claim_id for claim in summary.get('statements', []))):
                if status == 'PENDING':
                    self.review_decisions.pop(claim_id, None)
                else:
                    self.review_decisions[claim_id] = status
                return
        raise HTTPException(409, detail={'code': 'REVIEW_CLAIM_CHANGED',
                                        'message': 'Nhận định đã đổi. Hãy tải lại báo cáo.'})

    def target(self, target_id):
        for target in self.lookup['targets']:
            if target['document_number'] == target_id:
                return target
        raise HTTPException(404, detail={'code': 'ANALYSIS_TARGET_NOT_FOUND',
                                         'message': 'Đích không thuộc lượt phân tích này.'})

    def report(self):
        targets, unresolved, errors = [], [], []
        useful = bool(self.effects or self.lookup['targets'] or self.lookup['unresolved'])
        for entry in self.lookup['unresolved']:
            unresolved.append({
                'instruction_id': instruction_id(entry['instruction']),
                'target_id': None, 'amendment_id': None, 'operation': None,
                'instruction': entry['instruction'], 'reason': entry['reason'],
                'detail': entry['detail_reason'], 'mentioned_numbers': entry['mentioned_numbers'],
                'review_status': 'NEEDS_REVIEW', 'target_locator': None,
            })
        analyzed = 0
        for found in self.lookup['targets']:
            key = found['document_number']
            target = {**found, 'target_id': key, 'lookup_status': found['status'],
                      'report': None, 'source_bindings': {}, 'version_id': None,
                      'selection': None, 'error': self.attempt_errors.get(key)}
            if key in self.related_reviews:
                target['related_review'] = self.related_reviews[key]
            if target['error']:
                errors.append({'target_id': key, **target['error']})
            completed = self.comparisons.get(key)
            instructions = {instruction_id(src): src for src in found['instructions']}
            results_by_instruction = {}
            warnings = {}
            target['instruction_results'] = {}
            if completed:
                target.update(completed)
                report = target['report']
                target['status'] = report['status']
                analyzed += any(result['text_diff'] is not None for result in report['results'])
                warnings = {}
                for issue in report['warnings']:
                    aid = issue.get('amendment_id')
                    if aid and (aid not in warnings or issue.get('stage') == 'linker'):
                        warnings[aid] = issue
                for result in report['results']:
                    item = result['amendment']
                    identity = instruction_id(item['instruction'])
                    if item['applicability'] != 'OTHER_DOCUMENT' and identity in instructions:
                        results_by_instruction.setdefault(identity, []).append(result)
                target['instruction_results'] = {
                    identity: [result['amendment']['amendment_id'] for result in results]
                    for identity, results in results_by_instruction.items()
                }
            for identity, instruction in instructions.items():
                matched = results_by_instruction.get(identity, [])
                if not matched:
                    reason = ('COMPARISON_ERROR' if target['error'] else
                              'DIRECT_ANALYSIS_UNAVAILABLE' if completed else
                              'MISSING_V1' if found['status'] == 'NEEDS_V1' else 'V1_SELECTION_REQUIRED')
                    unresolved.append({
                        'instruction_id': identity, 'target_id': key, 'amendment_id': None,
                        'operation': None, 'instruction': instruction, 'reason': reason,
                        'detail': target['error']['message'] if target['error'] else found['selection_reason'],
                        'review_status': 'NEEDS_REVIEW', 'target_locator': None,
                    })
                for result in matched:
                    if result['text_diff'] is None:
                        item = result['amendment']
                        warning = warnings.get(item['amendment_id'], {})
                        unresolved.append({
                            'instruction_id': identity, 'target_id': key,
                            'amendment_id': item['amendment_id'], 'operation': item['operation'],
                            'instruction': instruction,
                            'reason': warning.get('code', 'DIRECT_ANALYSIS_UNAVAILABLE'),
                            'detail': item['review_reason'], 'review_status': 'NEEDS_REVIEW',
                            'target_locator': item['target_locator'],
                        })
            targets.append(target)
        checked = [findings for findings, _ in self.indirect.values() if findings is not None]
        impacts = [item for findings in checked for item in findings] if checked else None
        analysis_status = 'PARTIAL' if checked else 'NOT_RUN'
        indirect_warnings = [
            ('INDIRECT_ANALYSIS_SCOPE', key + ': ' + detail)
            for key, (_, detail) in self.indirect.items()
        ] or [('INDIRECT_ANALYSIS_NOT_RUN', 'Chưa phân tích tác động gián tiếp.')]
        return validate_s_report({
            'analysis_id': self.analysis_id,
            'amendment_document': self.amendment_document,
            'corpus_snapshot_id': self.catalog_snapshot_id,
            'coverage': {
                'source_kind': 'LOCAL_V1_CATALOG',
                'catalog_candidates': self.catalog_count,
                'target_count': len(targets), 'targets_with_diff': analyzed,
                'direct_analysis': ('NOT_RUN' if not self.comparisons and not errors else
                                    'FAILED' if not analyzed else
                                    'PARTIAL' if unresolved or errors or any(
                                        t['status'] != 'SUCCESS' for t in targets) else 'COMPLETE'),
                'retrieval': ('NOT_RUN' if not any(t.get('retrieval', {}).get('retrieval_attempted') for t in targets)
                              else 'COMPLETE' if targets and all(t.get('retrieval', {}).get('state') == 'READY' for t in targets)
                              else 'PARTIAL'), 'indirect_analysis': analysis_status,
            },
            'targets': targets, 'unresolved_amendments': unresolved,
            'effect_info': self.effects,
            'scope_check': self.scope_check,
            'version_check': self.version_check,
            'indirect_impacts': impacts,
            **({'related_conclusion': self.related_conclusion} if self.related_conclusion is not None else {}),
            'direct_conclusion': direct_report(targets, self.direct_conclusion, unresolved),
            'review_decisions': dict(self.review_decisions),
            'status': 'PARTIAL' if useful else 'FAILED',
            'warnings': [{'code': code, 'message': message} for code, message in [
                *indirect_warnings,
                *scope_warnings(self.scope_check),
                *version_warnings(self.version_check),
                *[(code, 'Chưa nhận diện được chỉ dẫn thuộc mẫu hỗ trợ.') for code in self.lookup['issues']],
            ]],
            'errors': errors,
        })

    def save_comparison(self, target_id, report, bindings, selection, retrieval=None):
        validate_report(report)
        identities = [report['base_document'], report['amendment_document'],
                      *report['reference_documents']]
        if ({doc['document_id'] for doc in identities} != bindings.keys()
                or bindings['s']['version_id'] != self.amendment_document['version_id']
                or any(any(bindings[doc['document_id']][key] != value for key, value in doc.items())
                       for doc in identities)):
            raise ValueError('Comparison sources do not match the S report')
        previous = self.comparisons.get(target_id, {}).get('direct_conclusion') or {}
        for claim in previous.get('statements', []):
            self.review_decisions.pop(claim['claim_id'], None)
        self.comparisons[target_id] = {
            'report': report, 'source_bindings': bindings,
            'selection': selection, 'version_id': bindings['v1']['version_id'],
            'retrieval': retrieval or {'state': 'NOT_RUN', 'items': [], 'issues': []},
        }
        self.attempt_errors.pop(target_id, None)


def snapshot_id(entries):
    ordered = sorted((entry.id, entry.summary()) for entry in entries)
    payload = json.dumps(ordered, ensure_ascii=False, sort_keys=True).encode()
    return 'catalog-sha256:' + sha256(payload).hexdigest()


class AnalysisStore:
    """Keep recent reports, with one update per report at a time."""

    def __init__(self, limit=8, ttl=1800):
        self.limit, self.ttl = limit, ttl
        self.entries = {}
        self.guard = Lock()

    def add(self, analysis):
        with self.guard:
            if len(self.entries) >= self.limit:
                oldest = sorted(self.entries.values(), key=lambda value: value.touched)
                for entry in oldest:
                    if not entry.lock.locked():
                        del self.entries[entry.analysis_id]
                        break
                else:
                    raise HTTPException(503, detail={'code': 'ANALYSIS_CAPACITY',
                                                     'message': 'Máy chủ đang bận. Hãy thử lại.'})
            self.entries[analysis.analysis_id] = analysis
            return analysis.report()

    @contextmanager
    def access(self, analysis_id):
        with self.guard:
            entry = self.entries.get(analysis_id)
            if entry is None or (monotonic() - entry.touched > self.ttl and not entry.lock.locked()):
                self.entries.pop(analysis_id, None)
                raise HTTPException(404, detail={'code': 'ANALYSIS_EXPIRED',
                                                 'message': 'Lượt phân tích đã hết hạn. Hãy tìm đích từ S lại.'})
            if not entry.lock.acquire(blocking=False):
                raise HTTPException(409, detail={'code': 'ANALYSIS_BUSY',
                                                 'message': 'Lượt phân tích đang xử lý một đích.'})
            entry.touched = monotonic()
        try:
            yield entry
        finally:
            entry.touched = monotonic()
            entry.lock.release()


class PersistentAnalysisStore:
    """SQLite snapshots with atomic publication and revision conflict detection."""
    VERSION = 1

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.guard = Lock()
        self.active = set()
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS analyses (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, updated REAL NOT NULL, payload TEXT NOT NULL, filename TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS analysis_revisions (id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(id, revision))")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def encode(self, analysis):
        state = {f.name: getattr(analysis, f.name) for f in fields(Analysis) if f.name not in {'lock', 'touched'}}
        return json.dumps({'schema_version': self.VERSION, 'state': state}, ensure_ascii=False, allow_nan=False, sort_keys=True)

    def decode(self, payload):
        stored = json.loads(payload)
        if stored['schema_version'] != self.VERSION:
            raise ValueError('Unsupported analysis storage version')
        analysis = Analysis(**stored['state'])
        analysis.report()
        return analysis

    def add(self, analysis):
        try:
            report = analysis.report()
        except SReportValidationError as exc:
            raise HTTPException(500, detail={'code': 'S_REPORT_INVALID', 'message': 'Báo cáo chưa qua kiểm tra dữ liệu.'}) from exc
        with self.connect() as db:
            db.execute('INSERT INTO analyses VALUES (?, ?, ?, ?, ?)',
                       (analysis.analysis_id, 1, time(), self.encode(analysis), analysis.amendment_document['filename']))
        return report

    def recent(self):
        with self.connect() as db:
            rows = db.execute('SELECT id, filename, updated FROM analyses ORDER BY updated DESC LIMIT 30').fetchall()
        return [dict(analysis_id=aid, filename=filename, updated_at=updated) for aid, filename, updated in rows]

    @contextmanager
    def access(self, analysis_id):
        with self.guard:
            if analysis_id in self.active:
                raise HTTPException(409, detail={'code': 'ANALYSIS_BUSY', 'message': 'Lượt phân tích đang xử lý.'})
            self.active.add(analysis_id)
        try:
            with self.connect() as db:
                row = db.execute('SELECT revision, payload FROM analyses WHERE id = ?', (analysis_id,)).fetchone()
            if row is None:
                raise HTTPException(404, detail={'code': 'ANALYSIS_EXPIRED', 'message': 'Không tìm thấy lượt phân tích đã lưu.'})
            revision, payload = row
            try:
                analysis = self.decode(payload)
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(409, detail={'code': 'ANALYSIS_STORAGE_INVALID', 'message': 'Bản lưu không khớp hợp đồng báo cáo hiện tại.'}) from exc
            yield analysis
            analysis.report()
            updated = self.encode(analysis)
            if updated != payload:
                with self.connect() as db:
                    changed = db.execute('UPDATE analyses SET revision = ?, updated = ?, payload = ? WHERE id = ? AND revision = ?',
                                         (revision + 1, time(), updated, analysis_id, revision)).rowcount
                    if changed == 1:
                        db.execute('INSERT INTO analysis_revisions VALUES (?, ?, ?)', (analysis_id, revision, payload))
                    else:
                        raise HTTPException(409, detail={'code': 'ANALYSIS_CHANGED', 'message': 'Phiên đã được cập nhật. Hãy tải lại báo cáo.'})
        except SReportValidationError as exc:
            raise HTTPException(500, detail={'code': 'S_REPORT_INVALID', 'message': 'Báo cáo chưa qua kiểm tra dữ liệu; bản lưu trước vẫn được giữ.'}) from exc
        finally:
            with self.guard:
                self.active.discard(analysis_id)
