"""Chain the versions of a document in the corpus and read its state at a date.

The corpus holds each document as it was published, not as consolidated text,
so a chain here says which amending documents took effect before a given date,
with the instruction that proves each link. It never rewrites the text and
never claims a provision's current wording.

Only amending edges that resolve to a document in the corpus can be chained.
A link with an unreadable effective date, or an amending document outside the
corpus, keeps the document at "cần rà soát" instead of being dropped, because a
missing link is exactly what the reader has to check by hand.
"""
from collections import defaultdict
import re

from ..document_processing.document_number import normalize_document_number
from ..document_processing.target_lookup import parse_vn_date

_ITEM_ID = re.compile(r'ItemID=(\d+)')

AMENDING_RELATIONS = ('AMENDS', 'SUPPLEMENTS', 'REPEALS')
ENDING_RELATIONS = ('REPEALS',)
HISTORY_LIMITS = (
    'Chuỗi phiên bản dựng từ các chỉ dẫn sửa đổi đọc được trong kho; văn bản sửa đổi '
    'nằm ngoài kho không tạo được mắt xích nên được ghi là cần rà soát.',
    'Kho giữ bản công bố của từng văn bản, chưa hợp nhất nội dung sửa đổi, nên hệ thống '
    'không khẳng định nguyên văn quy định đang có hiệu lực.',
    'Chuỗi ở cấp văn bản. Vị trí điều khoản trong chỉ dẫn được nêu kèm để rà soát, '
    'chưa dùng để nối phiên bản của từng quy định.',
)
RELATION_LABELS = {'AMENDS': 'sửa đổi', 'SUPPLEMENTS': 'bổ sung', 'REPEALS': 'bãi bỏ'}


def _date(value):
    return parse_vn_date(value)


def _iso(value):
    return value.isoformat() if value else None


def _evidence(edge):
    first = (edge.get('evidence') or [{}])[0]
    return {'document_id': first.get('document_id'), 'source_refs': first.get('source_refs') or [],
            'quote': first.get('quote', '')}


class VersionHistory:
    """Index the amending edges of a corpus graph by the document they touch."""

    def __init__(self, nodes, edges):
        self.nodes = nodes
        self.incoming = defaultdict(list)
        self.unresolved = defaultdict(list)
        for edge in edges:
            if edge['relation'] not in AMENDING_RELATIONS:
                continue
            target = edge['target_id']
            if target in nodes:
                self.incoming[target].append(edge)
            else:
                self.unresolved[target].append(edge)
        self.by_catalog_id = {node['dataset_id']: node_id for node_id, node in nodes.items()
                              if node.get('dataset_id')}
        self.by_filename = {}
        for node_id, node in nodes.items():
            path = (node.get('source') or {}).get('path')
            if path:
                self.by_filename.setdefault(path.rsplit('/', 1)[-1], node_id)

    def knows_snapshot(self, digest):
        """Tell whether a file's hash is the corpus copy of a document."""
        return bool(digest) and any((node.get('version') or {}).get('snapshot_sha256') == digest
                                    for node in self.nodes.values())

    def node_for_snapshot(self, digest):
        """Find the corpus document a file's hash belongs to, if any."""
        if not digest:
            return None, None
        for node_id, node in self.nodes.items():
            if (node.get('version') or {}).get('snapshot_sha256') == digest:
                return node_id, node
        return None, None

    def node_for_catalog_id(self, catalog_id):
        node_id = self.by_catalog_id.get(str(catalog_id or ''))
        return node_id, self.nodes.get(node_id)

    def node_for_candidate(self, candidate):
        """Find the graph node of a V1 candidate by catalog id, else by its file."""
        found = _ITEM_ID.search(str(candidate.get('source') or ''))
        if found:
            node_id, node = self.node_for_catalog_id(found[1])
            if node is not None:
                return found[1], node_id, node
        node_id = self.by_filename.get(candidate.get('filename') or '')
        node = self.nodes.get(node_id)
        return (node.get('dataset_id') if node else None), node_id, node

    def amendments(self, node_id):
        """Return the amending documents of one document, oldest first.

        One amending document usually carries several instructions, so the
        instructions are grouped under the document that issued them.
        """
        grouped = {}
        for edge in self.incoming.get(node_id, []):
            source = self.nodes[edge['source_id']]
            version = source.get('version') or {}
            row = grouped.setdefault(edge['source_id'], {
                'document_id': edge['source_id'],
                'document_number': source.get('number') or source.get('number_raw'),
                'title': source.get('title', ''),
                'effective_date': _iso(_date(version.get('effective_date_reported'))),
                'issued_date': version.get('issued_date_reported') or None,
                'snapshot_sha256': version.get('snapshot_sha256'),
                'relations': [], 'instructions': [],
            })
            if edge['relation'] not in row['relations']:
                row['relations'].append(edge['relation'])
            row['instructions'].append({
                'relation': edge['relation'],
                'relation_label': RELATION_LABELS.get(edge['relation'], edge['relation']),
                'scope': list(edge.get('scope') or []),
                'evidence': _evidence(edge),
            })
        rows = sorted(grouped.values(), key=lambda row: (row['effective_date'] is None,
                                                         row['effective_date'] or '',
                                                         row['document_number'] or ''))
        for row in rows:
            row['instruction_count'] = len(row['instructions'])
            row['relation_label'] = ', '.join(RELATION_LABELS.get(name, name)
                                              for name in row['relations'])
        return rows


def _same_document(left, right):
    """Tell whether two document numbers name the same document."""
    if not left or not right:
        return False
    try:
        return normalize_document_number(left) == normalize_document_number(right)
    except ValueError:
        return left.strip() == right.strip()


def _effective_date_of_s(effects):
    """Read the date S itself starts to apply, with the clause as evidence."""
    for effect in effects or []:
        if effect.get('scope') != 'AMENDMENT_DOCUMENT':
            continue
        found = _date(effect.get('text', ''))
        if found:
            evidence = (effect.get('evidence') or [{}])[0]
            return {'date': _iso(found),
                    'evidence': {'document_id': evidence.get('document_id'),
                                 'source_refs': evidence.get('source_refs') or [],
                                 'quote': evidence.get('quote', '')}}
    return {'date': None, 'evidence': None}


def reference_date(document_date, effects):
    """Pick the date the chain is read at, and keep both dates of S.

    The question is which version of the target was in force when S's
    instructions start to apply, so the effective date of S is the moment that
    answers it. The issued date is only a fallback: between the two dates
    another amendment can already have taken effect, and reading the chain at
    the issued date would file that amendment after the moment.
    """
    effective = _effective_date_of_s(effects)
    dates = {'document_date': document_date or None,
             'effective_date': effective['date'],
             'effective_date_evidence': effective['evidence']}
    if effective['date']:
        return {**dates, 'date': effective['date'], 'basis': 'S_EFFECTIVE_DATE',
                'basis_label': 'ngày S có hiệu lực theo chính văn bản S',
                'evidence': effective['evidence'],
                'note': ('' if not document_date or document_date == effective['date'] else
                         f'S ban hành ngày {document_date} và có hiệu lực từ {effective["date"]}. '
                         'Chuỗi được đọc tại ngày có hiệu lực, vì đó là lúc chỉ dẫn của S bắt đầu áp dụng.')}
    if document_date:
        return {**dates, 'date': document_date, 'basis': 'S_DOCUMENT_DATE',
                'basis_label': 'ngày ban hành của S', 'evidence': None,
                'note': ('Chính văn bản S chưa nêu ngày có hiệu lực đọc được, nên chuỗi được đọc tại '
                         'ngày ban hành của S. Nếu S có hiệu lực muộn hơn, một sửa đổi có hiệu lực '
                         'trong khoảng giữa sẽ bị xếp sau mốc này.')}
    return {**dates, 'date': None, 'basis': 'UNKNOWN', 'basis_label': 'chưa đọc được',
            'evidence': None, 'note': ''}


def _target_history(history, target, amendment_date, amendment_number=None,
                    amendment_digest=None, identified=True):
    """Say where the corpus copy of one target stands at the date of S."""
    number = target['document_number']
    base = {'document_number': number, 'catalog_id': None, 'document_id': None,
            'effective_date': None, 'amendments_before': [], 'amendments_same_day': [],
            'amendments_after': [], 'amendments_undated': [],
            'status': 'NEEDS_REVIEW', 'reason': ''}

    def review(reason, **extra):
        return {**base, **extra, 'status': 'NEEDS_REVIEW', 'reason': reason}

    candidates = target.get('candidates') or []
    if not candidates:
        return review(f'Kho chưa có bản {number} để gắn vào đồ thị nên chưa dựng được chuỗi phiên bản. '
                      'Cần nộp V1 hoặc xác nhận phiên bản bằng tay.')
    resolved = {}
    for candidate in candidates:
        catalog_id, node_id, node = history.node_for_candidate(candidate)
        if node is not None:
            resolved[node_id] = (catalog_id, node)
    if len(resolved) > 1:
        return review(f'Các bản {number} trong kho trỏ tới {len(resolved)} văn bản khác nhau trong đồ thị '
                      'mà chỉ dẫn chưa phân biệt được, nên chưa dựng được chuỗi phiên bản cho đích này.')
    if not resolved:
        return review(f'Đồ thị kho chưa có nút cho {number} nên chưa dựng được chuỗi phiên bản.')
    node_id, (catalog_id, node) = next(iter(resolved.items()))
    rows = [row for row in history.amendments(node_id)
            if not _same_document(row['document_number'], amendment_number)
            and not (amendment_digest and row['snapshot_sha256'] == amendment_digest)]
    own = _date((node.get('version') or {}).get('effective_date_reported'))
    base = {**base, 'catalog_id': catalog_id, 'document_id': node_id, 'effective_date': _iso(own)}
    undated = [row for row in rows if not row['effective_date']]
    if amendment_date is None:
        return review('Chưa đọc được ngày ban hành của S và chính văn bản S cũng chưa nêu ngày có '
                      f'hiệu lực, nên chưa xác định được bản {number} đang có hiệu lực tại thời điểm '
                      'S. Có thể bổ sung ngày của S để dựng chuỗi.', amendments_undated=undated)
    before = [row for row in rows if row['effective_date'] and row['effective_date'] < amendment_date]
    same_day = [row for row in rows if row['effective_date'] == amendment_date]
    after = [row for row in rows if row['effective_date'] and row['effective_date'] > amendment_date]
    base = {**base, 'amendments_before': before, 'amendments_same_day': same_day,
            'amendments_after': after, 'amendments_undated': undated}
    same_day_note = ('' if not same_day else
                     ' Cùng mốc thời điểm còn có ' + ', '.join(row['document_number'] for row in same_day)
                     + (', trong đó có thể có chính S vì S chưa đọc được số hiệu.' if not identified
                        else '.'))
    expiry = _date((node.get('version') or {}).get('expiry_date_reported'))
    base['expiry_date'] = _iso(expiry)
    if expiry and _iso(expiry) <= amendment_date:
        return {**base, 'status': 'NEEDS_REVIEW',
                'reason': f'Danh mục ghi ngày hết hiệu lực {expiry:%d/%m/%Y} trước hoặc trùng mốc S. '
                          'Cần kiểm tra phạm vi hết hiệu lực và quy định chuyển tiếp.'}
    if own is None:
        return {**base, 'status': 'NEEDS_REVIEW',
                'reason': f'Kho chưa ghi ngày có hiệu lực của {number} nên chưa đặt được mốc đầu '
                          'của chuỗi phiên bản.'}
    if _iso(own) == amendment_date:
        return {**base, 'status': 'NEEDS_REVIEW',
                'reason': 'V1 và S cùng ngày có hiệu lực, cần xác minh thứ tự áp dụng.'}
    if _iso(own) > amendment_date:
        return {**base, 'status': 'NEEDS_REVIEW',
                'reason': f'{number} có hiệu lực từ {own:%d/%m/%Y}, sau ngày của S, nên cần rà soát '
                          'lại việc chọn đích.'}
    if undated:
        return {**base, 'status': 'NEEDS_REVIEW',
                'reason': f'{len(undated)} văn bản {RELATION_LABELS["AMENDS"]} {number} chưa đọc được '
                          'ngày có hiệu lực nên chưa chốt được bản đang có hiệu lực tại thời điểm S.'}
    repealed = [row for row in before if any(name in ENDING_RELATIONS for name in row['relations'])]
    if repealed:
        return {**base, 'status': 'REPEALED_BEFORE_S',
                'reason': f'{number} đã bị bãi bỏ một phần hoặc toàn bộ bởi '
                          + ', '.join(row['document_number'] for row in repealed)
                          + ' trước ngày của S. Cần rà soát phần còn hiệu lực trước khi đối chiếu.'}
    if before:
        return {**base, 'status': 'AMENDED_BEFORE_S',
                'reason': f'Trước ngày của S đã có {len(before)} văn bản sửa đổi, bổ sung {number}: '
                          + ', '.join(row['document_number'] for row in before)
                          + '. Bản trong kho là bản công bố, chưa hợp nhất các sửa đổi này, nên cần '
                            'rà soát xem V1 có đúng phiên bản ngay trước S hay không.' + same_day_note}
    if same_day:
        return {**base, 'status': 'NEEDS_REVIEW',
                'reason': (f'Kho có văn bản tác động tới {number} đúng vào mốc thời điểm đang xét: '
                           + ', '.join(row['document_number'] for row in same_day)
                           + ('. S chưa đọc được số hiệu nên chưa loại trừ được chính S khỏi danh sách '
                              'này; cần rà soát bằng tay.' if not identified else
                              '. Cần rà soát thứ tự áp dụng trong cùng ngày.'))}
    return {**base, 'status': 'CURRENT_AT_S',
            'reason': f'Trong kho chưa thấy văn bản nào sửa đổi, bổ sung hay bãi bỏ {number} có hiệu '
                      f'lực trước ngày của S. Bản công bố từ {own:%d/%m/%Y} là bản gần nhất đọc được.'}


def check_versions(history, lookup, amendment_date, amendment_number=None, amendment_digest=None,
                   effects=None):
    """Return the version state of every target at the date of S."""
    if history is None:
        return None
    moment = reference_date(amendment_date or None, effects)
    amendment_date = moment['date']
    identified = bool(amendment_number) or history.knows_snapshot(amendment_digest)
    targets = [_target_history(history, target, amendment_date, amendment_number, amendment_digest,
                               identified)
               for target in lookup['targets']]
    settled = [row for row in targets if row['status'] == 'CURRENT_AT_S']
    pending = [row for row in targets if row['status'] != 'CURRENT_AT_S']
    if not targets:
        status, reason = 'NOT_RUN', 'Chưa có đích nào để dựng chuỗi phiên bản.'
    elif not pending:
        status = 'CURRENT_AT_S'
        reason = (f'{len(settled)}/{len(targets)} đích chưa thấy sửa đổi nào có hiệu lực trước ngày '
                  'của S trong kho.')
    else:
        status = 'NEEDS_REVIEW'
        reason = ('Cần rà soát phiên bản của: '
                  + ', '.join(row['document_number'] for row in pending) + '.')
        if settled:
            reason += (' Các đích còn lại chưa thấy sửa đổi trước ngày của S: '
                       + ', '.join(row['document_number'] for row in settled) + '.')
    return {'status': status, 'reason': reason, 'amendment_date': amendment_date,
            'amendment_date_basis': moment['basis'], 'amendment_date_label': moment['basis_label'],
            'amendment_document_date': moment['document_date'],
            'amendment_effective_date': moment['effective_date'],
            'amendment_date_note': moment['note'],
            'subject': 'CATALOG_COPY',
            'subject_note': ('Chuỗi nói về bản đang có trong kho của từng đích, dựng lúc nhận S. '
                             'Đây chưa phải kết luận về file V1 mà người dùng chọn hoặc nộp; '
                             'sau khi chọn V1, phần so sánh sẽ đối chiếu lại theo hash của file đó.'),
            'amendment_identified': identified,
            'amendment_date_evidence': moment['evidence'],
            'targets': targets, 'targets_current': len(settled),
            'targets_needing_review': len(pending), 'limits': list(HISTORY_LIMITS)}


def describe_v1(history, candidate, digest, target=None):
    """Say how the V1 actually used relates to the copy the chain describes.

    `check_versions` runs when S is uploaded, over the copy in the corpus. Once
    the user picks or uploads a V1, this compares that file's hash with the
    corpus copy so the report never passes the corpus history off as a
    statement about another file.
    """
    if history is None:
        return None
    node_id = node = None
    if candidate:
        _, node_id, node = history.node_for_candidate(candidate)
    if node is None:
        node_id, node = history.node_for_snapshot(digest)
    if node is None:
        # The file is not a corpus copy; name the copy the chain describes, if there is one.
        for other in (target or {}).get('candidates') or []:
            _, node_id, node = history.node_for_candidate(other)
            if node is not None:
                return {'status': 'DIFFERENT_FROM_CORPUS_COPY', 'document_id': node_id,
                        'snapshot_sha256': (node.get('version') or {}).get('snapshot_sha256'),
                        'reason': 'File V1 đang dùng không phải bản trong kho, nên chuỗi phiên bản chỉ mô tả '
                                  'bản trong kho. Cần rà soát xem file này là phiên bản nào.'}
        return {'status': 'NOT_IN_CORPUS', 'document_id': None, 'snapshot_sha256': None,
                'reason': 'File V1 đang dùng không khớp bản nào trong kho, nên chuỗi phiên bản của kho '
                          'không nói gì về chính file này.'}
    snapshot = (node.get('version') or {}).get('snapshot_sha256')
    if snapshot == digest:
        return {'status': 'MATCHES_CORPUS_COPY', 'document_id': node_id, 'snapshot_sha256': snapshot,
                'reason': 'File V1 đang dùng đúng là bản trong kho mà chuỗi phiên bản mô tả.'}
    return {'status': 'DIFFERENT_FROM_CORPUS_COPY', 'document_id': node_id,
            'snapshot_sha256': snapshot,
            'reason': 'File V1 đang dùng khác bản trong kho, nên chuỗi phiên bản chỉ mô tả bản trong kho. '
                      'Cần rà soát xem file này là phiên bản nào.'}


def version_warnings(check):
    if not check or check['status'] in ('NOT_RUN', 'CURRENT_AT_S'):
        return []
    return [('S_VERSION_NEEDS_REVIEW', check['reason'])]


def provision_history(check, number, selection, locator):
    """Restrict document history to potentially overlapping instructions."""
    copy = selection.get('corpus_copy') or {}
    target = next((t for t in (check or {}).get('targets', [])
                   if t['document_number'] == number and t.get('document_id') == copy.get('document_id')), None)
    if not target or not copy.get('document_id') or copy.get('status') != 'MATCHES_CORPUS_COPY':
        return dict(state='UNKNOWN', reason='Chưa gắn đúng bản chụp V1 với lịch sử.', links=[])
    labels = {part.split()[0]: part.split()[1] for part in locator.casefold().split(' / ')
              if len(part.split()) >= 2}
    links = []
    for group in ('amendments_before', 'amendments_same_day', 'amendments_undated'):
        for entry in target.get(group, []):
            for instruction in entry['instructions']:
                scope = instruction['scope']
                # Only a disjoint, unambiguous article can safely eliminate a link.
                articles = [s.casefold() for s in scope if s.casefold().startswith('điều ')]
                if (len(articles) == 1 and re.fullmatch(r'điều \d+[a-zđ]?', articles[0])
                        and 'điều' in labels and articles[0] != 'điều ' + labels['điều']):
                    continue
                links.append(dict(group=group, number=entry['document_number'], document_id=entry['document_id'],
                                  effective_date=entry['effective_date'], **instruction))
    clear = (not links and target['status'] == 'CURRENT_AT_S'
             and check.get('amendment_date_basis') == 'S_EFFECTIVE_DATE')
    return dict(state='NO_PRIOR_CHANGE_FOUND' if clear else 'NEEDS_REVIEW',
                as_of=check.get('amendment_effective_date'), reason=target['reason'], links=links)


def reconstruct_provision(history, graph, root, comparison, seed):
    """Replay only exact, dated whole-unit replacements on a matched source."""
    from hashlib import sha256
    from zipfile import BadZipFile
    from xml.etree.ElementTree import ParseError
    from .document_graph import CORPUS_DIR
    from ..document_processing.document_adapter import adapt_documents
    from ..document_processing.amendment_linker import link_amendments
    from ..document_processing.parser.legal_structure_parser import parse_docx

    if not history['links'] or graph is None:
        return
    history['reconstruction'] = 'NEEDS_REVIEW'
    dates = [link['effective_date'] for link in history['links']]
    if (any(link['group'] != 'amendments_before' for link in history['links'])
            or not all(dates) or len(set(dates)) != len(dates)):
        return

    def read(identity, role):
        node = graph.nodes[identity]
        path = (root / node['source']['path']).resolve(strict=True)
        if not path.is_relative_to((root / CORPUS_DIR).resolve()):
            raise ValueError('Outside snapshot')
        if sha256(path.read_bytes()).hexdigest() != node['version']['snapshot_sha256']:
            raise ValueError('Stale source')
        return parse_docx(path, document_id=role)

    try:
        base_id = comparison['selection']['corpus_copy']['document_id']
        base = read(base_id, 'v1')
        if graph.nodes[base_id]['version']['snapshot_sha256'] != comparison['source_bindings']['v1']['content_sha256']:
            return
        steps = []
        for link in history['links']:
            source = read(link['document_id'], 's')
            items, _ = link_amendments(adapt_documents([base, source]), verified_base_number=seed['number'])
            matches = [item for item in items if item['target_locator'] == seed['locator']
                       and item['instruction']['source_refs'] == link['evidence']['source_refs']
                       and item['instruction']['quote'] == link['evidence']['quote']]
            if len(matches) != 1:
                return
            item = matches[0]
            if (item['operation'] != 'AMEND' or item['after_basis'] != 'QUOTED'
                    or item['applicability'] != 'APPLIES' or not item['after_text']):
                return
            steps.append(dict(document_id=link['document_id'], effective_date=link['effective_date'],
                              text=item['after_text'], evidence=[e for e in item['evidence']
                                                                if e['document_id'] == 's']))
        history.update(reconstruction='PROVISIONAL', steps=steps, text_before_s=steps[-1]['text'])
    except (KeyError, TypeError, ValueError, OSError, ParseError, BadZipFile):
        return
