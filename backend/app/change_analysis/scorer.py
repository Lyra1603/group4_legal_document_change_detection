"""Classify semantic aspects and apply the supported severity rules."""
from .semantic_diff import deadline_values

PROPOSED_LEVELS = {'LIMITED_PROCEDURE': 'MEDIUM', 'SUBSTANTIAL_CHANGE': 'HIGH', 'CORE_REVERSAL': 'CRITICAL'}
LEVEL_ORDER = ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')


def impact_proposal(change, incomplete):
    if change['is_meaningful_change'] is not True:
        return {}
    supported = [a for a in change['aspects'] if a.get('impact_rule') in PROPOSED_LEVELS
                 and a.get('affected_party') and a.get('impact_reason') and a.get('evidence') and a.get('needs_review')]
    if not supported:
        return {}
    level = max((PROPOSED_LEVELS[a['impact_rule']] for a in supported), key=LEVEL_ORDER.index)
    highest = [a for a in supported if PROPOSED_LEVELS[a['impact_rule']] == level]
    return dict(proposed_significance=level, proposal_aspect_ids=[a['aspect_id'] for a in highest],
                proposal_reason=' '.join(dict.fromkeys(a['impact_reason'] for a in highest)),
                proposal_scope='PARTIAL' if incomplete or len(supported) != len(change['aspects']) else 'COVERED')


PRIORITY = ('CONSEQUENCES_SANCTIONS', 'RIGHTS_DUTIES_ACTIONS', 'SUBJECT_OBJECT',
            'CONDITIONS_EXCEPTIONS', 'PROCEDURE_AUTHORITY', 'TIME_QUANTITY',
            'SCOPE_EFFECT_TRANSITION', 'DEFINITIONS_REFERENCES')


def score_changes(semantic):
    scores = []
    incomplete = bool(semantic.get('coverage', {}).get('unexplained_indices'))
    for change in semantic['changes']:
        aspects = change['aspects']
        groups = {a['field_group'] for a in aspects}
        category = next((g for g in PRIORITY if g in groups), None)
        level = None
        warnings = [entry['review_reason'] or 'Nhận định ngữ nghĩa cần kiểm tra.'
                    for entry in (change, *aspects) if entry['needs_review']]
        if change['is_meaningful_change'] is False and not aspects:
            category, level = 'WORDING_ONLY', 'LOW'
            reason = 'Chỉ đổi cách diễn đạt, giữ nguyên nghĩa.'
        elif change['is_meaningful_change'] is True and aspects and not incomplete and not warnings and all(
            aspect['field_group'] == 'TIME_QUANTITY'
            and aspect['old_quote'] and aspect['new_quote']
            and deadline_values(aspect['old_quote'], aspect['new_quote']) == (
                aspect['old_value'], aspect['new_value'])
            and all(any(quote in ref['quote'] for ref in aspect['evidence'])
                    for quote in (aspect['old_quote'], aspect['new_quote']))
            for aspect in aspects
        ):
            level = 'HIGH'
            reason = 'Thời hạn thay đổi và có trích dẫn đối chiếu trước và sau.'
        else:
            reason = ('Cần đối chiếu các vùng còn thiếu trước khi chấm mức tác động.' if incomplete else
                      'Chưa đủ căn cứ chấm mức tác động theo tiêu chí.')
            warnings.append(reason)
        score = {'change_id': change['change_id'], 'category': category, 'significance': level,
                 'is_critical': False if level is not None else None, 'reason': reason,
                 'needs_review': bool(warnings), 'review_reason': ' '.join(dict.fromkeys(warnings))}
        if level is not None:
            score['basis'] = 'RUBRIC_RULE'
        score.update(impact_proposal(change, incomplete))
        scores.append(score)
    return scores
