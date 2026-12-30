"""Adapted from Ngọc Anh's src/text_diff/diff_engine.py at 92074d51536d.

Same character-based SequenceMatcher logic; returns the shared TypedDict rather
than maintaining a second set of Pydantic contracts.
"""
from difflib import SequenceMatcher
from itertools import zip_longest

from ..schemas.contracts import AmendmentItem, TextDiffResult


def validate_text_diff(item: AmendmentItem, result: TextDiffResult | None) -> None:
    """Check code-point offsets and reconstruct both unchanged gaps and after.

    Offsets are half-open slices of the original strings, never normalized text.
    A missing side permits only None; an empty string is a known, valid side.
    """
    before, after = item['before_text'], item['after_text']
    if before is None or after is None:
        if result is not None:
            raise ValueError('Cannot diff unknown content')
        return
    if result is None or result['amendment_id'] != item['amendment_id']:
        raise ValueError('Missing Text Diff or amendment ID mismatch')
    old_cursor = new_cursor = 0
    pieces = []
    for change in result['changes']:
        i, j, a, b = (change[k] for k in ('old_start', 'old_end', 'new_start', 'new_end'))
        if any(type(v) is not int for v in (i, j, a, b)):
            raise ValueError('Text Diff offsets must be integers')
        if not (old_cursor <= i <= j <= len(before) and new_cursor <= a <= b <= len(after)):
            raise ValueError('Text Diff offsets overlap or are out of bounds')
        if before[i:j] != change['old_text'] or after[a:b] != change['new_text']:
            raise ValueError('Text Diff spans do not match input')
        expected = 'INSERT' if i == j else 'DELETE' if a == b else 'REPLACE'
        if (i == j and a == b) or change['type'] != expected or before[i:j] == after[a:b]:
            raise ValueError('Invalid Text Diff operation')
        if before[old_cursor:i] != after[new_cursor:a]:
            raise ValueError('Text Diff omits a changed gap')
        pieces.extend((before[old_cursor:i], change['new_text']))
        old_cursor, new_cursor = j, b
    pieces.append(before[old_cursor:])
    if before[old_cursor:] != after[new_cursor:] or ''.join(pieces) != after:
        raise ValueError('Text Diff does not reconstruct after_text')


def compute_text_diff(item: AmendmentItem) -> TextDiffResult | None:
    before, after = item['before_text'], item['after_text']
    if before is None or after is None:
        return None
    if before == after:
        return {'amendment_id': item['amendment_id'], 'changes': []}
    # If the complete shorter text starts at zero in both inputs, this is
    # necessarily the earliest longest match, even for repetitive clauses.
    # Do not trim arbitrary prefixes: that can change SequenceMatcher offsets.
    if after.startswith(before):
        ops = [('insert', len(before), len(before), len(before), len(after))]
    elif before.startswith(after):
        ops = [('delete', len(after), len(before), len(after), len(after))]
    else:
        ops = SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
    changes = []
    for tag, i, j, a, b in ops:
        if tag != 'equal':
            changes.append({'type': tag.upper(), 'old_text': before[i:j], 'new_text': after[a:b],
                            'old_start': i, 'old_end': j, 'new_start': a, 'new_end': b})
    return {'amendment_id': item['amendment_id'], 'changes': changes}


def semantic_regions(diff, limit=280):
    """Partition literal Text Diff ranges for semantic review without changing Text Diff.

    Parts of an oversized replacement share its original index; their pairing
    is a presentation partition, not an inferred legal alignment.
    """
    def split(text, start):
        parts = []
        offset = 0
        while offset < len(text):
            end = min(offset + limit, len(text))
            if end < len(text):
                boundary = max(text.rfind(' ', offset + limit // 2, end),
                               text.rfind('\n', offset + limit // 2, end))
                if boundary >= 0:
                    end = boundary + 1
            parts.append((start + offset, start + end, text[offset:end]))
            offset = end
        return parts

    regions = []
    for index, change in enumerate(diff['changes']):
        old = split(change['old_text'], change['old_start'])
        new = split(change['new_text'], change['new_start'])
        for part, (left, right) in enumerate(zip_longest(old, new), 1):
            left = left or (change['old_end'], change['old_end'], '')
            right = right or (change['new_end'], change['new_end'], '')
            regions.append(dict(region_id=f'r{index + 1}.{part}', text_diff_index=index,
                                old_start=left[0], old_end=left[1], old_text=left[2],
                                new_start=right[0], new_end=right[1], new_text=right[2]))
    return regions
