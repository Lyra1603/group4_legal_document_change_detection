"""Read the prebuilt corpus graph for the shared demo."""
from collections import Counter, defaultdict
from functools import cached_property
from hashlib import sha256
import json
import re
import unicodedata
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .civil_semantic_graph import RULE_ID, extract_attributes
from .document_graph import CORPUS_DIR
from .knowledge_graph_results import KnowledgeGraphResults
from .provision_dependency import build_provision_dependencies
from ..document_processing.parser.legal_structure_parser import parse_docx


def search_key(text):
    normalized = unicodedata.normalize('NFD', text.casefold().replace('đ', 'd'))
    plain = ''.join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r'\s*([/-])\s*', r'\1', plain.replace('–', '-').replace('—', '-'))


SEMANTIC_CASES = {
    "RG-04": ("dataset:159372", "dataset:147004",
              "Điểm a khoản 1 Điều 6 xác định mốc đăng ký quyền sử dụng đất. "
              "Khoản 2 Điều 23 sử dụng mốc đăng ký để xác định hiệu lực đối kháng."),
    "BLDS-319": ("dataset:159372", "dataset:95942",
                 "Điểm a khoản 1 Điều 6 xác định mốc đăng ký đối với quyền sử dụng đất. "
                 "Khoản 2 Điều 319 dùng thời điểm đăng ký để xác định hiệu lực đối kháng của thế chấp."),
}


def semantic_endpoint(nodes, root, node_id, endpoint, role=None, *, require_role=False):
    node = nodes.get(node_id)
    if node is None:
        raise ValueError('NODE_MISSING')
    if endpoint['document_id'] != node_id or endpoint['number'] != node.get('number'):
        raise ValueError('IDENTITY_MISMATCH')
    digest = endpoint['version_sha256']
    if not digest or digest != (node.get('version') or {}).get('snapshot_sha256'):
        raise ValueError('SNAPSHOT_MISMATCH')
    corpus = (root / CORPUS_DIR).resolve()
    path = (root / node['source']['path']).resolve()
    if not path.is_relative_to(corpus) or unicodedata.normalize('NFC', path.relative_to(corpus).as_posix()) != endpoint['path']:
        raise ValueError('SOURCE_PATH_MISMATCH')
    try:
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('DOCX_CHANGED')
        tree = parse_docx(path, document_id=node_id)
    except (OSError, BadZipFile, ParseError) as exc:
        raise ValueError('DOCX_UNREADABLE') from exc
    fields = ('article', 'clause', 'point', 'source_ref', 'start', 'end', 'quote')
    match = next((item for item in extract_attributes(tree, node_id, node.get('number'))
                  if all(item[field] == endpoint[field] for field in fields)
                  and (role is None or item["values"].get("semantic_role", {}).get("code") == role)), None)
    if match is None:
        raise ValueError('QUOTE_OR_LOCATOR_MISMATCH')
    evidence = {**{field: endpoint[field] for field in fields},
                'document_id': node_id, 'source_refs': [endpoint['source_ref']],
                'version_sha256': digest, 'path': node['source']['path']}
    if require_role:
        if not match['values'].get('semantic_role') or any(endpoint.get(k) != v for k, v in match.items()):
            raise ValueError('SEMANTIC_ROLE_MISMATCH')
        return endpoint, evidence
    return evidence


def load_semantic_cases(path, nodes, root):
    try:
        cases = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return [], ['SEMANTIC: RESULT_MISSING']
    except (OSError, ValueError):
        return [], ['SEMANTIC: RESULT_INVALID']
    if not isinstance(cases, list):
        return [], ['SEMANTIC: RESULT_INVALID']

    accepted, issues = [], []
    for case_id, (source_id, target_id, explanation) in SEMANTIC_CASES.items():
        matches = [case for case in cases if isinstance(case, dict) and case.get('case') == case_id]
        if not matches:
            continue
        case = matches[0]
        if any(other != case for other in matches[1:]):
            issues.append(f'{case_id}: CONFLICTING_RESULTS')
            continue
        edge = case.get('edge')
        expected = {'type': 'SEMANTIC', 'status': 'SUPPORTED', 'rule_id': RULE_ID,
                    'relation': 'REGISTRATION_TIME_APPLIES',
                    'source_id': source_id, 'target_id': target_id}
        if (case.get('passed') is not True or not isinstance(edge, dict)
                or any(edge.get(key) != value for key, value in expected.items())
                or (edge.get('directed') is not False
                    and edge.get('direction') != 'SOURCE_SETS_EVENT_USED_BY_TARGET')):
            issues.append(f'{case_id}: CASE_NOT_VERIFIED')
            continue
        evidence = []
        for side, role in [('source', 'sets_registration_time'), ('target', 'uses_registration_time')]:
            try:
                evidence.append(semantic_endpoint(nodes, root, edge[side + '_id'], edge[side], role))
            except (TypeError, KeyError, AttributeError):
                issues.append(f'{case_id} · {side}: SOURCE_METADATA_INVALID')
            except ValueError as exc:
                issues.append(f'{case_id} · {side}: {exc}')
        if len(evidence) == 2:
            accepted.append(dict(id='semantic:' + case_id, case_id=case_id, rule_id=RULE_ID,
                                 source_id=source_id, target_id=target_id, relation='SEMANTIC',
                                 evidence=evidence, directed=False, explanation=explanation))
    return accepted, issues


class DocumentGraphView:
    def __init__(self, path, *, semantic_path=None, root=None, knowledge_results=None):
        graph = json.loads(path.read_text(encoding='utf-8'))
        self.corpus_binding = graph.get('corpus_binding')
        self.nodes = {node['id']: node for node in graph['nodes']}
        if len(self.nodes) != len(graph['nodes']) or not all(isinstance(k, str) and k for k in self.nodes):
            raise ValueError('Duplicate or invalid graph node ID')
        self.edges = [edge for edge in graph['edges'] if edge['relation'] != 'SEMANTIC']
        self.semantic_review = (['SEMANTIC: USE_VERIFIED_CASE_FILE']
                                if len(self.edges) != len(graph['edges']) else [])
        if semantic_path is not None:
            edges, issues = load_semantic_cases(semantic_path, self.nodes, root)
            self.edges[0:0] = edges
            self.semantic_review.extend(issues)
        self.knowledge = None
        self.rule_edges = []
        provision_counts = {}
        semantic_status = 'PILOT' if semantic_path is not None else 'NOT_LOADED'
        if knowledge_results is not None:
            try:
                self.knowledge = KnowledgeGraphResults(
                    knowledge_results, self.corpus_binding, self.nodes, root, semantic_endpoint)
            except (OSError, KeyError, TypeError, ValueError):
                self.semantic_review.append('KNOWLEDGE_RESULTS_SOURCE_VERIFICATION_FAILED')
                semantic_status = 'REVIEW_REQUIRED'
            else:
                pilot_pairs = {tuple((edge['source_id'], edge['target_id'],
                                      *(end['quote'] for end in edge['evidence'][:2])))
                               for edge in self.edges if edge['relation'] == 'SEMANTIC'}
                self.edges[0:0] = [edge for edge in self.knowledge.edges
                                   if (edge['source_id'], edge['target_id'],
                                       *(end['quote'] for end in edge['evidence'][:2])) not in pilot_pairs]
                self.rule_edges = self.knowledge.rule_edges
                self.semantic_review.extend(self.knowledge.issues)
                semantic_status = 'REVIEW_REQUIRED' if self.knowledge.issues else 'CORPUS_RULES'
        # This rule starts from the complete, snapshot-bound direct graph and
        # reopens both DOCX. It does not require/provider-index a selected pilot.
        if self.corpus_binding and graph.get('summary', {}).get('corpus_docx') is not None:
            extra, provision_counts = build_provision_dependencies(self.edges, self.nodes, root)
            self.edges[0:0] = extra
            if semantic_status == 'NOT_LOADED':
                semantic_status = 'CORPUS_DIRECT_RULES'
        document_pairs = {frozenset((edge['source_id'], edge['target_id']))
                          for edge in self.edges if edge['relation'] != 'SEMANTIC'}
        for edge in self.edges:
            if edge['relation'] == 'SEMANTIC':
                edge.setdefault('semantic_basis', 'ATTRIBUTE_RULE')
                edge['has_document_relation'] = frozenset((edge['source_id'], edge['target_id'])) in document_pairs
        self.semantic_sources = defaultdict(list)
        for edge in self.edges:
            if edge.get('case_id') in SEMANTIC_CASES:
                number = self.nodes[edge['source_id']]['number']
                self.semantic_sources[number].append(edge)
        self.incident = defaultdict(list)
        for edge in self.edges:
            for key in ('source_id', 'target_id'):
                node_id = edge[key]
                if node_id not in self.nodes:
                    raise ValueError('Graph edge has an unknown endpoint')
                self.incident[node_id].append(edge)
        node_statuses = defaultdict(int)
        for node in self.nodes.values():
            node_statuses[node['full_text_status']] += 1
        semantic_edges = sum(edge['relation'] == 'SEMANTIC' for edge in self.edges)
        self.summary = dict(node_count=len(self.nodes), edge_count=len(self.edges),
                            full_text_counts=dict(node_statuses),
                            direct_edge_count=len(self.edges) - semantic_edges,
                            semantic_edge_count=semantic_edges, semantic_review=self.semantic_review,
                            semantic_data_status=semantic_status, knowledge_results_loaded=self.knowledge is not None)
        if self.knowledge is not None or provision_counts:
            inventory = {unicodedata.normalize('NFC', row['path']): row['sha256']
                         for row in self.corpus_binding['files']}
            documents = self.knowledge.document_status.values() if self.knowledge else ()
            matched = {n['path'] for n in documents
                       if n.get('version_sha256') and inventory.get(n.get('path')) == n['version_sha256']}
            semantic = [edge for edge in self.edges if edge['relation'] == 'SEMANTIC']
            self.summary['semantic_coverage'] = dict(
                files_in_snapshot=len(self.corpus_binding['files']),
                files_matched=len(matched) if self.knowledge is not None else None,
                docs_with_verified_edge=len({edge[end] for edge in semantic
                                             for end in ('source_id', 'target_id')}),
                edges_by_rule=dict(Counter(edge.get('rule_id', 'PILOT') for edge in semantic)),
                edges_by_basis=dict(Counter(edge['semantic_basis'] for edge in semantic)),
                edges_without_document_relation=sum(not edge['has_document_relation'] for edge in semantic),
                review_decisions=(self.knowledge.counts['NEEDS_REVIEW'] if self.knowledge else 0)
                                 + provision_counts.get('review_candidates', 0),
                rejected_decisions=self.knowledge.counts['REJECTED'] if self.knowledge else 0,
                **provision_counts,
            )
        self.default_id = ('dataset:56666' if 'dataset:56666' in self.nodes
                           else next(iter(self.incident), next(iter(self.nodes), None)))
        self.index = []
        for node in self.nodes.values():
            identifiers = tuple(search_key(node.get(field) or '') for field in ('number', 'number_raw', 'id'))
            title = search_key(node.get('title') or '')
            self.index.append((' '.join((*identifiers, title)), identifiers, node))

    @cached_property
    def overview(self):
        """Return the whole topology. Evidence is fetched in the selected view."""
        indices = {key: index for index, key in enumerate(self.nodes)}
        return {
            **self.summary,
            'nodes': [
                dict(id=node['id'], number=node.get('number') or node.get('number_raw'),
                     title=node.get('title'), full_text_status=node['full_text_status'])
                for node in self.nodes.values()
            ],
            'edges': [
                [indices[edge['source_id']], indices[edge['target_id']], edge['relation']]
                for edge in self.edges
            ],
        }

    @cached_property
    def overview_json(self):
        return json.dumps(self.overview, ensure_ascii=False, allow_nan=False,
                          separators=(',', ':')).encode('utf-8')

    def selection(self, node_id, offset, limit, *, relations=None):
        node = self.nodes[node_id]
        edges = self.incident.get(node_id, [])
        semantic_count = sum(edge['relation'] == 'SEMANTIC' for edge in edges)
        if relations is not None:
            edges = [edge for edge in edges if edge['relation'] in relations]
        page = edges[offset:offset + limit]
        neighbor_ids = dict.fromkeys(edge['target_id'] if edge['source_id'] == node_id
                                     else edge['source_id'] for edge in page)
        return dict(node=node, neighbors=[self.nodes[key] for key in neighbor_ids],
                    edges=page, total=len(edges), semantic_count=semantic_count, offset=offset, limit=limit)

    def search(self, query, offset, limit):
        needle = search_key(query).strip()
        terms = needle.split()
        # Preserve partial and title matches, including alternative editions.
        # An exact identifier must outrank a suffix of a different number.
        exact, rest = [], []
        for key, identifiers, node in self.index:
            if needle and needle in identifiers:
                exact.append(node)
            elif all(term in key for term in terms):
                rest.append(node)
        matches = exact + rest
        return dict(matches=matches[offset:offset + limit], total=len(matches),
                    offset=offset, limit=limit)
