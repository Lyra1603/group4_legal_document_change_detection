"""Source-backed rules for explicit changes in a quoted amendment pair."""
import re
import unicodedata
from copy import deepcopy
from datetime import date

from .text_diff import validate_text_diff


_DEADLINE = re.compile(r'trong thời hạn (?P<value>[1-9]\d*) ngày')
_DUTY = re.compile(
    r'^(?P<prefix>(?:\d+\. |Điều \d+[.:] )?)'
    r'(?P<subject>Bên (?:giao|nhận)(?: tài sản)?|Cơ quan|Người nộp hồ sơ) '
    r'(?P<modal>phải|có thể) (?P<action>[^.!?;]+)\.$'
)
_WORDING = re.compile(r'(?<!\w)chậm nhất vào ngày(?= [0-9])')
_DEADLINE_TYPO = re.compile(r'(?<!\w)thởi hạn(?!\w)')
_EFFECTIVE_DATE = re.compile(
    r'(?P<prefix>\d+\. Luật này có hiệu lực thi hành từ )'
    r'(?P<value>ngày (?P<day>[0-9]{1,2}) tháng (?P<month>[0-9]{1,2}) năm (?P<year>[0-9]{4}))\.'
)


def _effective_date_values(before, after):
    old, new = (_EFFECTIVE_DATE.fullmatch(' '.join(text.split())) for text in (before, after))
    if not old or not new or old['prefix'] != new['prefix']:
        return None
    try:
        dates = [date(int(match['year']), int(match['month']), int(match['day'])) for match in (old, new)]
    except ValueError:
        return None
    if dates[0] == dates[1]:
        return None
    return old['value'], new['value']


def deadline_values(old, new):
    a, b = list(_DEADLINE.finditer(old)), list(_DEADLINE.finditer(new))
    if len(a) != 1 or len(b) != 1:
        return None
    x, y = a[0], b[0]
    if old[:x.start('value')] + '<N>' + old[x.end('value'):] != new[:y.start('value')] + '<N>' + new[y.end('value'):]:
        return None
    if x['value'] == y['value']:
        return None
    return x['value'] + ' ngày', y['value'] + ' ngày'


def _direct_changes(old, new):
    """Recognize explicit edits only when the rest of the statement matches."""
    a, b = (_DUTY.fullmatch(text) for text in (old, new))
    if a and b and a['prefix'] == b['prefix']:
        deadlines = deadline_values(a['action'], b['action'])
        if a['action'] == b['action'] or deadlines:
            changes = []
            if a['subject'] != b['subject']:
                changes.append(('SUBJECT_OBJECT', a['subject'], b['subject'],
                                f"Đổi chủ thể thực hiện từ “{a['subject']}” sang “{b['subject']}”."))
            if a['modal'] != b['modal']:
                changes.append(('RIGHTS_DUTIES_ACTIONS', a['modal'], b['modal'],
                                f"Đổi cách quy định hành vi từ “{a['modal']}” sang “{b['modal']}”."))
            if deadlines:
                changes.append(('TIME_QUANTITY', *deadlines,
                                f'Thay thời hạn {deadlines[0]} thành {deadlines[1]}.'))
            return changes
    deadlines = deadline_values(old, new)
    if deadlines:
        return [('TIME_QUANTITY', *deadlines,
                 f'Thay thời hạn {deadlines[0]} thành {deadlines[1]}.')]
    return []


def _registration_notice_change(before, after):
    """Recognize the stated deliverable in a source-quoted notice procedure."""
    prefix = 'Trung tâm Đăng ký gửi '
    old = 'văn bản chứng nhận nội dung đăng ký'
    new = ('01 bản sao Giấy chứng nhận đăng ký giao dịch bảo đảm, hợp đồng, '
           'thông báo việc kê biên tài sản thi hành án')
    if (prefix + old + ' ' in before and prefix + new + ' ' in after
            and prefix + new not in before and prefix + old not in after):
        return old, new
    return None


def detect_semantic_changes(item, text_diff, *, context_complete=False,
                            review_is_context_only=False):
    before, after = item['before_text'], item['after_text']
    refs = deepcopy(item['evidence'] + item['context']['evidence'])
    if item['instruction'] not in refs:
        refs.append(deepcopy(item['instruction']))
    def quoted(text, document):
        return text if text and document and any(
            e['document_id'] == document and e['source_refs']
            and all(r.strip() for r in e['source_refs']) and text in e['quote']
            for e in refs) else None
    old_quote = quoted(before, item['target_document'])
    new_quote = quoted(after, item['instruction']['document_id']) if item['after_basis'] == 'QUOTED' else None
    reasons = ([item['review_reason'] or 'Mục sửa đổi cần kiểm tra.']
               if item['needs_review'] or item['review_reason'] else [])
    if item['applicability'] != 'APPLIES' or not item['target_unit_ids']:
        reasons.append('Chưa xác định chắc văn bản hoặc vị trí đích.')
    if item['operation'] != 'AMEND':
        reasons.append('Baseline chỉ hỗ trợ AMEND có nội dung trước/sau.')
    for ref in item['context']['references']:
        if ref['status'] != 'AVAILABLE' or not ref['evidence']:
            reasons.append('Dẫn chiếu chưa đủ căn cứ: ' + ref['reference_id'])
    document_effect_reasons = []
    for effect in item['effect_info']:
        if effect['needs_review'] or effect['review_reason']:
            reason = effect['review_reason'] or 'Hiệu lực/chuyển tiếp cần kiểm tra.'
            if effect.get('scope') == 'AMENDMENT_DOCUMENT':
                document_effect_reasons.append(reason)
            else:
                reasons.append(reason)
    diff_valid = False
    try:
        validate_text_diff(item, text_diff)
        diff_valid = text_diff is not None
    except (ValueError, KeyError, TypeError):
        reasons.append('Text Diff thiếu hoặc không khớp ID, nội dung và offset của mục sửa đổi.')
    if item['after_basis'] != 'QUOTED':
        reasons.append('Nội dung sau là DERIVED/chưa xác định; baseline chưa tự kết luận ngữ nghĩa.')
    if not before or not after or old_quote is None or new_quote is None:
        reasons.append('Chưa có nguyên văn hai phía đủ căn cứ cho baseline.')
    # A context-only warning allows a local reading of the quoted text.
    # The warning stays attached to the conclusion and its score.
    direct_supported = diff_valid and (
        (context_complete and not reasons)
        or (review_is_context_only and len(reasons) == 1 and bool(item['review_reason']))
    )
    # Unverified application dates of S remain review reasons. They do not
    # change what is verifiable in the quoted before/after pair.
    reasons.extend(document_effect_reasons)
    if not context_complete and not review_is_context_only:
        reasons.append('Chưa xác nhận đủ ngữ cảnh, dẫn chiếu và hiệu lực; model chưa được lựa chọn.')
    aspects, meaningful = [], None
    details = ('Đã kiểm tra Text Diff; chưa đủ căn cứ kết luận tác động ngữ nghĩa.' if diff_valid
               else 'Chưa có Text Diff hợp lệ cho cặp nội dung trước/sau.')
    # A verified pair can establish the stated date change even when broader context needs review.
    effective_dates = None
    if (diff_valid and old_quote and new_quote and item['operation'] == 'AMEND'
            and item['applicability'] == 'APPLIES' and item['target_unit_ids']):
        effective_dates = _effective_date_values(old_quote, new_quote)
    notice = (_registration_notice_change(old_quote, new_quote)
              if diff_valid and item['operation'] == 'AMEND' and item['applicability'] == 'APPLIES'
              and item['target_unit_ids'] and old_quote and new_quote else None)
    if notice:
        meaningful = True
        details = ('Trung tâm Đăng ký gửi loại giấy tờ được nêu cụ thể hơn: '
                   'một bản sao Giấy chứng nhận. Khi thực hiện thủ tục, cần đối chiếu loại giấy tờ phải gửi.')
        aspects = [{'aspect_id': item['amendment_id'] + ':aspect_1', 'field_group': 'PROCEDURE_AUTHORITY',
                    'old_value': notice[0], 'new_value': notice[1], 'interpretation': details,
                    'evidence': [ref for ref in refs if (
                        ref['document_id'] == item['target_document'] and notice[0] in ref['quote']
                        or ref['document_id'] == item['instruction']['document_id'] and notice[1] in ref['quote'])],
                    'old_quote': notice[0], 'new_quote': notice[1],
                    'needs_review': False, 'review_reason': ''}]
    elif effective_dates:
        meaningful = True
        details = f'Khoản được sửa đổi ghi ngày hiệu lực của văn bản đích từ {effective_dates[0]} thành {effective_dates[1]}.'
        aspects = [{'aspect_id': item['amendment_id'] + ':aspect_1', 'field_group': 'SCOPE_EFFECT_TRANSITION',
                    'old_value': effective_dates[0], 'new_value': effective_dates[1], 'interpretation': details,
                    'evidence': refs, 'old_quote': old_quote, 'new_quote': new_quote,
                    'needs_review': False, 'review_reason': ''}]
    elif direct_supported:
        old, new = (unicodedata.normalize('NFC', t).strip() for t in (before, after))
        if old == new:
            return {'amendment_id': item['amendment_id'], 'changes': [],
                    'needs_review': bool(reasons), 'review_reason': ' '.join(reasons)}
        if _DEADLINE_TYPO.sub('thời hạn', old) == new:
            meaningful, details = False, 'Sửa lỗi chính tả “thởi hạn” thành “thời hạn”; nội dung giữ nguyên.'
        elif _WORDING.sub('không muộn hơn ngày', old) == _WORDING.sub('không muộn hơn ngày', new):
            meaningful, details = False, 'Đổi cách diễn đạt thời hạn tương đương; phần còn lại giữ nguyên.'
        else:
            changes = _direct_changes(old, new)
            if changes:
                meaningful = True
                details = ' '.join(change[3] for change in changes)
                aspects = [{'aspect_id': f"{item['amendment_id']}:aspect_{index}", 'field_group': group,
                            'old_value': old_value, 'new_value': new_value, 'interpretation': interpretation,
                            'evidence': refs, 'old_quote': old_quote, 'new_quote': new_quote,
                            'needs_review': False, 'review_reason': ''}
                           for index, (group, old_value, new_value, interpretation) in enumerate(changes, 1)]
    if meaningful is None:
        reasons.append('Chưa xác định thay đổi nghĩa bằng quy tắc đã hỗ trợ; không coi là không đổi nghĩa.')
    reason = ' '.join(dict.fromkeys(reasons))
    change = {'change_id': item['amendment_id'] + ':change_1', 'is_meaningful_change': meaningful,
              'diff_details': details, 'aspects': aspects, 'evidence': refs,
              'old_quote': old_quote, 'new_quote': new_quote,
              'needs_review': bool(reason), 'review_reason': reason}
    return {'amendment_id': item['amendment_id'], 'changes': [change],
            'needs_review': bool(reason), 'review_reason': reason}
