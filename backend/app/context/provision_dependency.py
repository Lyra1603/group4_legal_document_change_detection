"""Ground specific operative cross-references, not generic citations or similarity."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import re
from unicodedata import normalize
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from .document_graph import CORPUS_DIR, _CITATION, _number, _relations
from ..document_processing.parser.legal_structure_parser import parse_docx


RULE_ID = "OPERATIVE_PROVISION_REFERENCE"
_UNIT = r"[0-9]+[a-zđ]?"
_CUE = re.compile(
    rf"\b(?P<verb>thực hiện|áp dụng|xác định|giải quyết|xử lý|tính)\s+theo\s+"
    rf"(?:quy định\s+tại\s+)?(?:điểm\s+(?P<point>[a-zđ])\s+)?"
    rf"(?:khoản\s+(?P<clause>{_UNIT})\s+)?điều\s+(?P<article>{_UNIT})\s+(?:của\s+)?",
    re.I,
)
_EXCLUSION = re.compile(r'\b(?:không|chưa|trừ|thay vì)\b|[“”"]', re.I)
_TRACK_CHANGES = {"TRACKED_CHANGES"}
_BAD_REF = {"UNCLOSED_QUOTATION", "STRAIGHT_QUOTE"}


def reference(text):
    """Require one exact cited document and one operative, non-negated locator."""
    text = normalize("NFC", text)
    citations = list(_CITATION.finditer(text))
    if len(citations) != 1:
        return None
    cite = citations[0]
    lead = text[:cite.start()]
    matches = [m for m in _CUE.finditer(lead) if m.end() == len(lead)]
    if len(matches) != 1 or len(list(_CUE.finditer(lead))) != 1 or _EXCLUSION.search(lead):
        return None
    cue = matches[0]
    article, clause, point = (cue[key].casefold() if cue[key] else None
                              for key in ("article", "clause", "point"))
    if point is not None and clause is None:
        return None
    number = _number(cite["number"])
    if number:
        return number, (article, clause, point), cue["verb"].casefold()
    return None


def _units(articles):
    for article in articles:
        yield (article["label"], None, None), article
        for clause in article["children"]:
            if clause["kind"] != "CLAUSE":
                continue
            yield (article["label"], clause["label"], None), clause
            for point in clause["children"]:
                if point["kind"] == "POINT":
                    yield (article["label"], clause["label"], point["label"]), point


def _unique_locator(units, locator):
    article, clause, point = locator
    ancestors = {(article, None, None), locator}
    if point is not None:
        ancestors.add((article, clause, None))
    return all(len(units.get(key, ())) == 1 for key in ancestors)


def build_provision_dependencies(direct_edges, nodes, root):
    """Project additional edges only from exact excerpts in two graph-bound DOCX."""
    by_number = Counter(n["number"] for n in nodes.values() if n.get("number"))
    corpus = (root / CORPUS_DIR).resolve()
    counts = Counter()
    admitted = {}

    def eligible(node):
        number = node.get("number")
        return (node.get("full_text_status") == "AVAILABLE" and number
                and by_number[number] == 1 and not node.get("aliases"))

    @lru_cache(maxsize=64)
    def load(node_id):
        node = nodes[node_id]
        number = node["number"]
        try:
            path = (root / node["source"]["path"]).resolve(strict=True)
            digest = node["version"]["snapshot_sha256"]
            if not path.is_relative_to(corpus) or path.suffix.lower() != ".docx":
                return None
            if not digest or sha256(path.read_bytes()).hexdigest() != digest:
                return None
            tree = parse_docx(path, node_id)
            if any(w["code"] in _TRACK_CHANGES for w in tree["warnings"]):
                return None
        except (OSError, KeyError, TypeError, ValueError, ParseError, BadZipFile, RecursionError):
            return None
        blocks = {b["source_ref"]: b for b in tree["source_blocks"] if b["kind"] == "PARAGRAPH"}
        excluded = {ref for w in tree["warnings"] if w["code"] in _BAD_REF for ref in w["source_refs"]}
        units = defaultdict(list)
        source_locations = defaultdict(list)
        for locator, unit in _units(tree["articles"]):
            units[locator].append(unit)
            # An article's first paragraph is a heading, not operative body text.
            segments = unit["segments"][1:] if unit["kind"] == "ARTICLE" else unit["segments"]
            for seg in segments:
                ref = seg["source_ref"]
                if ref in blocks and ref not in excluded:
                    source_locations[ref].append((locator, seg))

        # A target-only document needs its locator and quote checked, but
        # rerunning the outgoing citation extractor there serves no purpose.
        source_blocks = tree["source_blocks"]

        @lru_cache(maxsize=1)
        def supported_refs():
            return {(row["target_number"], row["evidence"][0]["source_refs"][0])
                    for row in _relations(node_id, number, source_blocks, track_inline_quotes=True)
                    if row.get("relation") == "CITES"}

        return blocks, units, source_locations, supported_refs, digest, node["source"]["path"]

    def excerpt(doc, node_id, locator, seg):
        blocks, _, _, _, digest, path = doc
        ref = seg["source_ref"]
        return dict(document_id=node_id, article=locator[0], clause=locator[1], point=locator[2],
                    source_refs=[ref], source_ref=ref, start=seg["start"], end=seg["end"],
                    quote=blocks[ref]["text"][seg["start"]:seg["end"]],
                    version_sha256=digest, path=path)

    for row in direct_edges:
        if row["relation"] != "CITES":
            continue
        counts["direct_citations_checked"] += 1
        if row.get("basis") != "EXPLICIT_TEXT" or len(row.get("evidence", [])) != 1:
            continue
        evidence = row["evidence"][0]
        if len(evidence.get("source_refs", [])) != 1:
            continue
        found = reference(evidence.get("quote", ""))
        if not found:
            continue
        counts["explicit_candidates"] += 1
        number, locator, verb = found
        source_id, target_id = row["source_id"], row["target_id"]
        if (source_id == target_id or nodes[target_id].get("number") != number
                or not eligible(nodes[source_id]) or not eligible(nodes[target_id])):
            counts["review_candidates"] += 1
            continue
        source, target = load(source_id), load(target_id)
        ref = evidence["source_refs"][0]
        if (not source or not target
                or source[0].get(ref, {}).get("text") != evidence["quote"]
                or evidence.get("document_id") != source_id
                or len(source[2].get(ref, [])) != 1 or not _unique_locator(target[1], locator)
                or (number, ref) not in source[3]()):
            counts["review_candidates"] += 1
            continue
        source_loc, source_seg = source[2][ref][0]
        left = excerpt(source, source_id, source_loc, source_seg)
        if not _unique_locator(source[1], source_loc) or reference(left["quote"]) != found:
            counts["review_candidates"] += 1
            continue
        # For an article with numbered clauses, cite the first actual body passage
        # without implying it is the entire article. For a clause/point, use that unit.
        choices = [(loc, seg) for locations in target[2].values() for loc, seg in locations
                   if loc == locator or (locator[1] is None and loc[0] == locator[0])]
        choices = [item for item in choices if _unique_locator(target[1], item[0])]
        if not choices:
            counts["review_candidates"] += 1
            continue
        right = next((excerpt(target, target_id, loc, seg) for loc, seg in choices
                      if len(target[0][seg["source_ref"]]["text"][seg["start"]:seg["end"]].strip()) >= 12), None)
        if right is None:
            counts["review_candidates"] += 1
            continue
        key = (source_id, target_id, ref, source_seg["start"], locator)
        if key in admitted:
            continue
        identity = sha256(repr(key).encode("utf-8")).hexdigest()[:24]
        admitted[key] = dict(id=f"semantic:operative:{identity}", source_id=source_id,
                             target_id=target_id, relation="SEMANTIC", directed=True,
                             rule_id=RULE_ID, status="SUPPORTED", impact_status="NOT_ASSESSED",
                             semantic_basis="EXPLICIT_OPERATIVE_DEPENDENCY",
                             dependency_direction="SOURCE_DEPENDS_ON_TARGET",
                             target_locator=dict(zip(("article", "clause", "point"), locator)),
                             evidence=[left, right],
                             explanation=f"Quy định nguồn dùng cụm «{verb} theo» để viện dẫn đúng điều khoản đích. Quan hệ này không xác nhận hiệu lực hay tác động pháp lý.")
    return list(admitted.values()), {key: counts[key] for key in
                                   ("direct_citations_checked", "explicit_candidates", "review_candidates")}
