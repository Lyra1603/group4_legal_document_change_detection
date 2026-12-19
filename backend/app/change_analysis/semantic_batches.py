"""Plan bounded model requests without changing Text Diff IDs or source offsets."""
from dataclasses import dataclass
from itertools import groupby
import json

from ..document_processing.parser.legal_structure_parser import ARTICLE, CLAUSE, NUMERIC_POINT, POINT


@dataclass(frozen=True)
class Section:
    path: tuple[str, ...]
    start: int
    end: int


def _sections(text):
    markers = [(0, ())]
    article, clause, point = (), (), ()
    start = 0
    for line in text.splitlines(keepends=True):
        stripped = line.strip()
        if match := ARTICLE.match(stripped):
            article, clause, point = (f'Điều {match[1]}',), (), ()
        elif match := CLAUSE.match(stripped):
            clause, point = (f'khoản {match[1]}',), ()
        elif match := (NUMERIC_POINT.match(stripped) or POINT.match(stripped)):
            point = (f'điểm {match[1]}',)
        path = article + clause + point
        if path != markers[-1][1]:
            markers.append((start, path))
        start += len(line)
    return [
        Section(path, begin, end)
        for (begin, path), (end, _) in zip(markers, [*markers[1:], (len(text), ())])
        if begin < end
    ]


def _intersects(section, start, end):
    return (section.start <= start < section.end if start == end
            else start < section.end and end > section.start)


def _paths(sections, regions, side):
    return tuple(section.path for section in sections if any(
        _intersects(section, region[f'{side}_start'], region[f'{side}_end']) for region in regions))


def _size(prompt, payload):
    return len((prompt + json.dumps(payload, ensure_ascii=False, separators=(',', ':'))).encode('utf-8'))


def _window(source, sections, paths, regions, side, compact):
    if source is None:
        return None
    text = source['quote']
    start = min(region[f'{side}_start'] for region in regions)
    end = max(region[f'{side}_end'] for region in regions)
    if compact:
        start, end = max(0, start - 160), min(len(text), end + 160)
    else:
        bounds = [section for section in sections if section.path in paths]
        if bounds:
            start, end = min(start, bounds[0].start), max(end, bounds[-1].end)
    return {**source, 'quote': text[start:end]}


def plan_batches(payload, prompt, input_bytes, *, selected_ids=None):
    """Keep legal units together, including changes spanning their boundaries."""
    all_regions = payload['regions']
    regions = [r for r in all_regions if selected_ids is None or r['region_id'] in selected_ids]
    if not regions:
        return
    sides = ('old', 'new')
    sources = (payload['before'], payload['after'])
    sections = [_sections(source['quote']) if source else [] for source in sources]
    point_parents = [{section.path[:-1] for section in units
                      if section.path and section.path[-1].startswith('điểm ')} for units in sections]
    restructured = point_parents[0] ^ point_parents[1]

    def compact_regions(group):
        return [{key: r[key] for key in ('region_id', 'text_diff_index', 'old_text', 'new_text')}
                for r in group]

    def legal_paths(region):
        return frozenset(path[:-1] if path and path[:-1] in restructured and path[-1].startswith('điểm ') else path
                         for side, units in zip(sides, sections) for path in _paths(units, [region], side))

    groups = [list(group) for _, group in groupby(regions, key=legal_paths)]
    complete = len(regions) == len(all_regions)
    full = {**payload, 'regions': compact_regions(regions)}
    if complete and len(groups) == 1 and _size(prompt, full) <= input_bytes:
        yield full
        return

    def fit(group):
        paths = {path for side, units in zip(sides, sections) for path in _paths(units, group, side)}
        parents = {path[:-1] for path in paths if path and path[-1].startswith('điểm ')}
        paths.update(parents)
        paths.update(section.path for units in sections for section in units
                     if section.path[:-1] in (paths & restructured))
        old, new = [_window(source, units, paths, group, side, False)
                    for source, units, side in zip(sources, sections, sides)]
        scope = sorted({' / '.join(path) for path in paths if path})
        candidate = {**payload, 'before': old, 'after': new, 'regions': compact_regions(group),
                     'scope': scope}
        if _size(prompt, candidate) <= input_bytes:
            yield candidate
        elif len(group) > 1:
            middle = len(group) // 2
            yield from fit(group[:middle])
            yield from fit(group[middle:])
        else:
            old, new = [_window(source, units, paths, group, side, True)
                        for source, units, side in zip(sources, sections, sides)]
            yield {**candidate, 'before': old, 'after': new}

    for group in groups:
        yield from fit(group)
