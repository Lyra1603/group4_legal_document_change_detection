"""Validate offline Knowledge Graph results before presenting source evidence."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from unicodedata import normalize
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .civil_semantic_graph import RULE_ID, relate
from .corpus_snapshot import require_binding
from .document_graph import CORPUS_DIR
from ..document_processing.parser.legal_structure_parser import parse_docx


class KnowledgeGraphResults:
    def __init__(self, directory, graph_binding, graph_nodes, root, verify_endpoint):
        self.directory = directory
        self.root = root
        self.nodes = graph_nodes
        index = self._read("attribute-index.json")
        relations = self._read("relations.json")
        require_binding(graph_binding, index["corpus_binding"])
        if (index["schema_version"] != "1.0" or relations["schema_version"] != "1.0"
                or index["corpus_snapshot_sha256"] != relations["corpus_snapshot_sha256"]):
            raise ValueError("KNOWLEDGE_RESULTS_SNAPSHOT_MISMATCH")
        self.attribute_index = index["documents"]
        self.document_status = {node["document_id"]: node for node in self._read("nodes.json")}
        self.decisions = defaultdict(list)
        self.edges = []
        self.rule_edges = []
        self.issues = []
        self.counts = Counter()
        checked = {}
        seen = set()
        candidates = [(row, {"SUPPORTED"}) for row in relations["edges"]]
        candidates.extend((row, {"NEEDS_REVIEW", "REJECTED"}) for row in relations["other_decisions"])
        for result, allowed in candidates:
            status = result["status"]
            if (status not in allowed
                    or result["type"] != "SEMANTIC" or result["rule_id"] != RULE_ID or result["id"] in seen
                    or result["impact_status"] != "NOT_ASSESSED"):
                raise ValueError("KNOWLEDGE_RELATION_INVALID")
            seen.add(result["id"])
            evidence = []
            if status == "SUPPORTED":
                try:
                    evidence = self._supported_edge(result, verify_endpoint, checked)
                except (OSError, KeyError, TypeError, ValueError) as error:
                    self.issues.append(f"{result['id']} · {error}")
                    status = "NEEDS_REVIEW"
            for side in ("source", "target"):
                doc_id = result[side + "_id"]
                if status != "SUPPORTED":
                    self.decisions[doc_id].append({
                        "status": status, "rule_id": result["rule_id"], "reason":
                            "Cạnh không vượt qua kiểm tra nguồn." if result["status"] == "SUPPORTED" else result["reason"],
                    })
            if status == "SUPPORTED":
                self.edges.append({
                    "id": result["id"], "source_id": result["source_id"], "target_id": result["target_id"],
                    "relation": "SEMANTIC", "rule_id": result["rule_id"], "evidence": evidence,
                    "directed": False,
                    "status": status, "explanation": result["reason"], "impact_status": result["impact_status"],
                })
                self.rule_edges.append(result)
            self.counts[status] += 1

    def _read(self, filename):
        return json.loads((self.directory / filename).read_text(encoding="utf-8"))

    def _supported_edge(self, result, verify_endpoint, checked):
        documents = {}
        evidence = []
        endpoints = [(result["source_id"], result["source"]), (result["target_id"], result["target"]),
                     *((result["target_id"], row) for row in result["context_evidence"])]
        for doc_id, row in endpoints:
            key = doc_id, row["id"]
            if key not in checked:
                checked[key] = verify_endpoint(self.nodes, self.root, doc_id, row, require_role=True)
            verified_row, entry = checked[key]
            if verified_row != row:
                raise ValueError("RELATION_EVIDENCE_INCONSISTENT")
            evidence.append({**entry, 'semantic_role': row['values']['semantic_role']})
            document = documents.setdefault(doc_id, {**self.document_status[doc_id], "attributes": []})
            document["attributes"].append(row)
        for regenerated in relate(documents.values()):
            if (regenerated["id"] == result["id"] and regenerated["status"] == "SUPPORTED"
                    and all(regenerated[field] == result[field] for field in
                            ("reason", "directed", "relation", "scope", "source_id", "target_id"))
                    and regenerated["context_evidence"] == result["context_evidence"]):
                return evidence
        raise ValueError("RELATION_RULE_NOT_VERIFIED")

    def attributes(self, node_id, offset, limit):
        document = self.document_status.get(node_id)
        if document is None:
            return dict(status="INSUFFICIENT_DATA", reason="NO_RESULT_FOR_NODE", items=[], total=0)
        if document["status"] != "EXTRACTED":
            return dict(status=document["status"], reason=document["reason"], items=[], total=0,
                        relation_status=document["relation_status"], decisions=self.decisions.get(node_id, []))
        try:
            items, count = self._attribute_page(node_id, document, offset, limit)
        except (OSError, ValueError, KeyError, TypeError, ParseError, BadZipFile) as error:
            return dict(status="REVIEW_REQUIRED", reason=str(error), items=[], total=0)
        return dict(status="EXTRACTED", items=items, total=count, offset=offset, limit=limit,
                    version_sha256=document["version_sha256"], path=document["path"],
                    relation_status=document["relation_status"], decisions=self.decisions.get(node_id, []))

    def _attribute_page(self, node_id, document, offset, limit):
        node = self.nodes[node_id]
        digest = document["version_sha256"]
        corpus = (self.root / CORPUS_DIR).resolve()
        path = (self.root / node["source"]["path"]).resolve()
        if (not path.is_relative_to(corpus)
                or normalize("NFC", path.relative_to(corpus).as_posix()) != document["path"]
                or node["number"] != document["number"]
                or not digest or (node.get("version") or {}).get("snapshot_sha256") != digest
                or sha256(path.read_bytes()).hexdigest() != digest):
            raise ValueError("ATTRIBUTE_SOURCE_MISMATCH")
        blocks = {b["source_ref"]: b["text"] for b in parse_docx(path, node_id)["source_blocks"]}
        entry = self.attribute_index[node_id]
        count = entry["count"]
        if count != document["attributes_count"]:
            raise ValueError("ATTRIBUTE_INDEX_COUNT_MISMATCH")
        items = []
        with (self.directory / "attributes.jsonl").open("rb") as stream:
            stream.seek(entry["offset"])
            for index in range(min(offset + limit, count)):
                row = json.loads(stream.readline())
                if row["document_id"] != node_id:
                    raise ValueError("ATTRIBUTE_IDENTITY_MISMATCH")
                if index >= offset:
                    self._verify_attribute(row, blocks)
                    items.append(row)
        return items, count

    @staticmethod
    def _verify_attribute(row, blocks):
        block = blocks[row["source_ref"]]
        start, end = row["start"], row["end"]
        if not (0 <= start < end <= len(block) and row["quote"] == block[start:end]):
            raise ValueError("ATTRIBUTE_QUOTE_MISMATCH")
        for value in row["values"].values():
            if value["status"] == "FOUND" and not (
                    start <= value["start"] < value["end"] <= end
                    and block[value["start"]:value["end"]] == value["value"]):
                raise ValueError("ATTRIBUTE_VALUE_MISMATCH")
        for key in ("attachment_declaration_evidence", "attachment_link_evidence"):
            if row.get(key):
                evidence = row[key]
                if blocks[evidence["source_ref"]][evidence["start"]:evidence["end"]] != evidence["quote"]:
                    raise ValueError("ATTACHMENT_SOURCE_MISMATCH")
