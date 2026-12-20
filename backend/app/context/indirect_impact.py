"""Scoped S-report check against source-verified document graph relations."""
import re

from ..document_processing.document_number import normalize_document_number


# Positive findings depend on validation of a concrete S/V1/B mechanism.
# BLDS-319 has a verified relation, with no approved impact case in this scope.
_LAND_REGISTRATION = re.compile(
    r"Thời điểm có hiệu lực của đăng ký đối với quyền sử dụng đất[^;]*? là thời điểm ([^;]+)", re.I
)


def locator(end):
    return ' / '.join(f"{label} {end[key]}" for key, label in (
        ('article', 'Điều'), ('clause', 'khoản'), ('point', 'điểm')) if end.get(key))


def _trigger(text):
    match = _LAND_REGISTRATION.search(' '.join((text or '').split()))
    return match[1].strip('. ').casefold() if match else None


def dependency_reviews(graph, target_id, report, bindings):
    """Review incoming operative dependencies at the affected provision.

    Source A depends on target V1. An overlapping change can warrant review,
    but its effect on A requires an independent semantic assessment.
    """
    number = normalize_document_number(target_id)
    digest = bindings['v1']['content_sha256']
    matches = [node_id for node_id, node in getattr(graph, 'nodes', {}).items()
               if node.get('number') == number and (node.get('version') or {}).get('snapshot_sha256') == digest]
    if len(matches) != 1:
        return []
    node_id = matches[0]
    reviews = []
    for edge in getattr(graph, 'incident', {}).get(node_id, []):
        if edge.get('rule_id') != 'OPERATIVE_PROVISION_REFERENCE' or edge['target_id'] != node_id:
            continue
        dependent, cited = edge['evidence'][:2]
        if cited.get('version_sha256') != digest:
            continue
        cited_location = locator(edge.get('target_locator') or cited).casefold()
        for row in report['results']:
            item = row['amendment']
            if item.get('applicability') != 'APPLIES' or not (row.get('text_diff') or {}).get('changes'):
                continue
            changed = (item.get('target_locator') or '').split(' · ', 1)[0].casefold()
            if not changed or not cited_location or not (changed == cited_location or
                    changed.startswith(cited_location + ' / ') or cited_location.startswith(changed + ' / ')):
                continue
            evidence = [dict(role='S', **item['instruction'])]
            evidence.extend(dict(role='V1' if e['document_id'] == 'v1' else 'S: nội dung sau', **e)
                            for e in item.get('evidence', []) if e.get('document_id') in ('v1', 's'))
            evidence.extend([dict(role='V1: điều khoản dẫn chiếu', **cited), dict(role='B', **dependent)])
            reviews.append(dict(impact_id=f"{target_id}:{item['amendment_id']}:{edge['id']}",
                target_id=target_id, amendment_id=item['amendment_id'], change_id=None,
                edge_id=edge['id'], related_document_id=dependent['document_id'],
                related_document_number=graph.nodes[edge['source_id']]['number'],
                related_version_sha256=dependent['version_sha256'], related_locator=locator(dependent),
                status='NEEDS_REVIEW', needs_review=True,
                reason='B dẫn chiếu áp dụng quy định có phạm vi giao với phần V1 bị sửa. Cần đối chiếu nội dung thay đổi và điều kiện áp dụng của B.',
                semantic_basis='EXPLICIT_OPERATIVE_DEPENDENCY', dependency_role='B_DEPENDS_ON_V1', evidence=evidence))
    return reviews


def analyze_indirect(graph, target_id, report, bindings):
    """No positive result without a matched snapshot, provision and literal replacement."""
    if graph is None:
        return None, 'Chưa có đồ thị cùng cạnh ngữ nghĩa đã xác minh.'
    number = normalize_document_number(target_id)
    dependency = dependency_reviews(graph, target_id, report, bindings)
    candidates = graph.semantic_sources.get(number, ())
    if not candidates:
        return (dependency, 'Đã phát hiện điều khoản phụ thuộc cần rà soát.') if dependency else (None, 'Chưa có cạnh ngữ nghĩa đã xác minh cho văn bản đích này.')
    edges = [edge for edge in candidates
             if bindings['v1']['content_sha256'] == edge['evidence'][0]['version_sha256']]
    if not edges:
        return (dependency, 'Đã phát hiện điều khoản phụ thuộc cần rà soát.') if dependency else (None, 'Bản V1 đã chọn chưa khớp checksum của đầu cạnh ngữ nghĩa.')
    impacts = list(dependency)
    reviewed = bool(dependency)
    missing = False
    for edge in edges:
        v1, related = edge['evidence']
        source_locator = locator(v1).casefold()
        for result in report['results']:
            item = result['amendment']
            if item['applicability'] == 'OTHER_DOCUMENT' or not item.get('target_locator'):
                continue
            location = item['target_locator'].split(' · ', 1)[0].casefold()
            if location != source_locator:
                if (not re.fullmatch(r"điều [0-9]+[a-zđ]?(?: / khoản [0-9]+[a-zđ]?)?(?: / điểm [a-zđ])?", location)
                        or location.startswith(source_locator + ' / ') or source_locator.startswith(location + ' / ')):
                    missing = True
                else:
                    reviewed = True
                continue
            if (not result['text_diff'] or item['applicability'] != 'APPLIES' or item['after_basis'] != 'QUOTED'):
                missing = True
                continue
            old, new = _trigger(item['before_text']), _trigger(item['after_text'])
            if not old or not new:
                missing = True
                continue
            reviewed = True
            if old == new:
                continue
            if (edge.get('case_id') != 'RG-04' or _trigger(v1['quote']) != old
                    or 'sổ địa chính' not in old or 'cơ sở dữ liệu' not in new):
                missing = True
                continue
            s_evidence = next((e for e in item['evidence'] if e['document_id'] == 's'
                               and _trigger(e['quote']) == new), None)
            v1_evidence = next((e for e in item['evidence'] if e['document_id'] == 'v1'
                                and set(e['source_refs']) & set(v1['source_refs']) and _trigger(e['quote']) == old), None)
            if not s_evidence or not v1_evidence:
                missing = True
                continue
            impacts.append({
                'impact_id': f"{target_id}:{item['amendment_id']}:{edge['id']}",
                'target_id': target_id, 'amendment_id': item['amendment_id'], 'change_id': None,
                'edge_id': edge['id'], 'related_document_id': related['document_id'],
                'related_document_number': graph.nodes[edge['target_id']]['number'],
                'related_version_sha256': related['version_sha256'], 'related_locator': locator(related),
                'status': 'POTENTIALLY_AFFECTED',
                'reason': ('B sử dụng thời điểm đăng ký để xác định khi nào phát sinh hiệu lực đối kháng. '
                           'Với quyền sử dụng đất trong phạm vi đang xét, S thay mốc ghi vào Sổ địa chính '
                           'bằng mốc cập nhật vào Cơ sở dữ liệu. Cần đối chiếu hồ sơ để biết hai mốc thực tế có khác nhau.'),
                'needs_review': True,
                'evidence': [
                    dict(role='S', **item['instruction']), dict(role='S: nội dung sau', **s_evidence),
                    dict(role='V1: nội dung trước', **v1_evidence),
                    dict(role='B', document_id=related['document_id'], source_refs=related['source_refs'],
                         quote=related['quote'], path=related['path']),
                ],
            })
    if missing:
        return impacts if reviewed else None, 'Có chỉ dẫn chạm điều khoản nguồn hoặc chưa rõ vị trí. Cần căn cứ riêng để xác minh tác động tại từng quy định sử dụng mốc.'
    if reviewed:
        return impacts, 'Đã rà trong phạm vi các điều khoản và cạnh ngữ nghĩa hiện có.'
    return None, 'Chưa xác định được điều khoản cần rà theo cạnh ngữ nghĩa.'
