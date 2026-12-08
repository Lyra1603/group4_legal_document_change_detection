"""Read the prebuilt corpus graph for the shared demo."""
from collections import defaultdict
from functools import cached_property
from hashlib import sha256
import json
import unicodedata
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .civil_semantic_graph import extract_attributes
from .document_graph import CORPUS_DIR
from ..document_processing.parser.legal_structure_parser import parse_docx


def search_key(text):
    normalized = unicodedata.normalize('NFD', text.casefold().replace('đ', 'd'))
    return ''.join(char for char in normalized if not unicodedata.combining(char))


def semantic_endpoint(nodes, root, node_id, endpoint):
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
    if not path.is_relative_to(corpus) or path.relative_to(corpus).as_posix() != endpoint['path']:
        raise ValueError('SOURCE_PATH_MISMATCH')
    try:
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('DOCX_CHANGED')
        tree = parse_docx(path, document_id=node_id)
    except (OSError, BadZipFile, ParseError) as exc:
        raise ValueError('DOCX_UNREADABLE') from exc
    fields = ('article', 'clause', 'point', 'source_ref', 'start', 'end', 'quote')
    if not any(all(item[field] == endpoint[field] for field in fields)
               for item in extract_attributes(tree, node_id, node.get('number'))):
        raise ValueError('QUOTE_OR_LOCATOR_MISMATCH')
    return {**{field: endpoint[field] for field in fields},
            'document_id': node_id, 'source_refs': [endpoint['source_ref']],
            'version_sha256': digest, 'path': node['source']['path']}


def load_rg04(path, nodes, root):
    try:
        cases = json.loads(path.read_text(encoding='utf-8'))
        case, = (item for item in cases if item['case'] == 'RG-04')
        edge = case['edge']
        if (case['passed'] is not True or edge['type'] != 'SEMANTIC' or edge['status'] != 'SUPPORTED'
                or edge['direction'] != 'SOURCE_SETS_EVENT_USED_BY_TARGET'
                or edge['rule_id'] != 'LAND_SECURITY_REGISTRATION_TIME'
                or (edge['source_id'], edge['target_id']) != ('dataset:159372', 'dataset:147004')):
            raise ValueError('CASE_NOT_VERIFIED')
    except FileNotFoundError:
        return None, ['RG-04: RESULT_MISSING']
    except (OSError, ValueError, TypeError, KeyError):
        return None, ['RG-04: RESULT_INVALID']
    evidence, issues = [], []
    for side in ('source', 'target'):
        try:
            evidence.append(semantic_endpoint(nodes, root, edge[side + '_id'], edge[side]))
        except (TypeError, KeyError):
            issues.append(f'RG-04 · {side}: SOURCE_METADATA_INVALID')
        except ValueError as exc:
            issues.append(f'RG-04 · {side}: {exc}')
    if issues:
        return None, issues
    return dict(
        id='semantic:RG-04', case_id='RG-04', source_id=edge['source_id'], target_id=edge['target_id'],
        relation='SEMANTIC', evidence=evidence,
        explanation=('Điểm a khoản 1 Điều 6 xác định mốc đăng ký quyền sử dụng đất. '
                     'Khoản 2 Điều 23 sử dụng mốc đăng ký để xác định hiệu lực đối kháng.'),
    ), []


class DocumentGraphView:
    def __init__(self, path, *, semantic_path=None, root=None):
        graph = json.loads(path.read_text(encoding='utf-8'))
        self.corpus_binding = graph.get('corpus_binding')
        self.nodes = {node['id']: node for node in graph['nodes']}
        self.edges = graph['edges']
        self.semantic_review = []
        if semantic_path is not None:
            edge, self.semantic_review = load_rg04(semantic_path, self.nodes, root)
            if edge is not None:
                self.edges.insert(0, edge)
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
                            semantic_edge_count=semantic_edges, semantic_review=self.semantic_review)
        self.default_id = ('dataset:56666' if 'dataset:56666' in self.nodes
                           else next(iter(self.incident), next(iter(self.nodes), None)))
        self.index = [
            (search_key(' '.join(node.get(field) or '' for field in
                                 ('number', 'number_raw', 'title', 'id'))), node)
            for node in self.nodes.values()
        ]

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

    def selection(self, node_id, offset, limit, *, relations=None):
        node = self.nodes[node_id]
        edges = self.incident.get(node_id, [])
        if relations is not None:
            edges = [edge for edge in edges if edge['relation'] in relations]
        page = edges[offset:offset + limit]
        neighbor_ids = dict.fromkeys(edge['target_id'] if edge['source_id'] == node_id
                                     else edge['source_id'] for edge in page)
        return dict(node=node, neighbors=[self.nodes[key] for key in neighbor_ids],
                    edges=page, total=len(edges), offset=offset, limit=limit)

    def search(self, query, offset, limit):
        terms = search_key(query).split()
        matches = [node for key, node in self.index if all(term in key for term in terms)]
        return dict(matches=matches[offset:offset + limit], total=len(matches),
                    offset=offset, limit=limit)
