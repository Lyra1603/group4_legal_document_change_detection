"""Scoped S-report check against source-verified document graph relations."""
import re

from ..document_processing.document_number import normalize_document_number


_LAND_REGISTRATION = re.compile(
    r"Thời điểm có hiệu lực của đăng ký đối với quyền sử dụng đất[^;]*? là thời điểm ([^;]+)", re.I
)


def locator(end):
    return ' / '.join(f"{label} {end[key]}" for key, label in (
        ('article', 'Điều'), ('clause', 'khoản'), ('point', 'điểm')) if end.get(key))


def _trigger(text):
    match = _LAND_REGISTRATION.search(' '.join((text or '').split()))
    return match[1].strip('. ').casefold() if match else None


def analyze_indirect(graph, target_id, report, bindings):
    """No positive result without a matched snapshot, provision and literal replacement."""
    if graph is None:
        return None, 'Chưa có đồ thị cùng cạnh ngữ nghĩa đã xác minh.'
    number = normalize_document_number(target_id)
    edges = [edge for edge in graph.edges if edge['relation'] == 'SEMANTIC' and edge.get('case_id') == 'RG-04'
             and graph.nodes[edge['source_id']].get('number') == number]
    if not edges:
        return None, 'Chưa có cạnh ngữ nghĩa đã xác minh cho văn bản đích này.'
    impacts = []
    reviewed = False
    missing = False
    for edge in edges:
        v1, related = edge['evidence']
        if bindings['v1']['content_sha256'] != v1['version_sha256']:
            missing = True
            continue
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
            # Pilot supports the verified RG-04 mechanism and the actual land-registration replacement shape.
            if (_trigger(v1['quote']) != old or 'sổ địa chính' not in old or 'cơ sở dữ liệu' not in new):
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
        return impacts if reviewed else None, 'Có vị trí hoặc bản chụp chưa đủ căn cứ để kiểm chứng tác động.'
    if reviewed:
        return impacts, 'Đã rà trong phạm vi các điều khoản và cạnh ngữ nghĩa hiện có.'
    return None, 'Chưa xác định được điều khoản cần rà theo cạnh ngữ nghĩa.'
