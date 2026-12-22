"""Cross-target invariants for the persisted S report."""
import re

from .contracts import instruction_id
from .report_validation import validate_report
from ..change_analysis.direct_conclusion import _summary, direct_report


class SReportValidationError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise SReportValidationError(message)


def validate_s_report(report):
    require(isinstance(report, dict) and re.fullmatch(r'[0-9a-f]{32}', report.get('analysis_id', '')), 'Invalid analysis ID')
    require(report.get('status') in {'SUCCESS', 'PARTIAL', 'FAILED'}, 'Invalid S status')
    source = report['amendment_document']
    require(re.fullmatch(r'[0-9a-f]{64}', source['content_sha256']), 'Invalid S hash')
    targets = report['targets']
    number_ids = [target['target_id'] for target in targets]
    require(len(number_ids) == len(set(number_ids)), 'Duplicate S target')
    results = {}
    instructions = {}
    compared_targets = 0
    claims = {}
    for target in targets:
        tid = target['target_id']
        require(tid == target['document_number'], 'Target identity mismatch')
        refs = {instruction_id(row): row for row in target['instructions']}
        require(len(refs) == len(target['instructions']), 'Duplicate instruction ID')
        instructions[tid] = refs
        pair = target['report']
        mapping = target['instruction_results']
        if pair is None:
            require(not mapping and not target['source_bindings'], 'Pending target has comparison bindings')
            results[tid] = {}
            continue
        validate_report(pair)
        bindings = target['source_bindings']
        identities = [pair['base_document'], pair['amendment_document'], *pair['reference_documents']]
        require(set(bindings) == {row['document_id'] for row in identities}, 'Binding identities differ from pair report')
        for identity in identities:
            binding = bindings[identity['document_id']]
            require(all(binding.get(key) == value for key, value in identity.items()), 'Pair binding mismatch')
            require(re.fullmatch(r'[0-9a-f]{64}', binding['content_sha256']), 'Invalid version hash')
            require(binding['version_id'] == 'sha256:' + binding['content_sha256'], 'Version ID and hash disagree')
        require(bindings['s']['content_sha256'] == source['content_sha256'], 'Pair belongs to another S')
        require(target['version_id'] == bindings['v1']['version_id'], 'Target version mismatch')
        rows = {row['amendment']['amendment_id']: row for row in pair['results']}
        results[tid] = rows
        expected = {}
        for aid, row in rows.items():
            item = row['amendment']
            iid = instruction_id(item['instruction'])
            if item['applicability'] != 'OTHER_DOCUMENT' and iid in refs:
                expected.setdefault(iid, []).append(aid)
        require(mapping == expected, 'Instruction mapping does not match target results')
        compared_targets += any(row['text_diff'] is not None for row in rows.values())
        summary = target.get('direct_conclusion')
        if summary:
            require(summary['target_id'] == tid, 'Direct summary target mismatch')
            matched = [rows[aid] for ids in mapping.values() for aid in ids]
            require(summary['statistics'] == _summary(matched), 'Direct target statistics disagree')
            for claim in summary['statements']:
                require(claim['target_id'] == tid and claim['amendment_id'] in rows, 'Claim target or amendment mismatch')
                require(claim['claim_id'] not in claims, 'Duplicate claim ID')
                change = next((c for c in (rows[claim['amendment_id']].get('semantic_diff') or {}).get('changes', [])
                               if c['change_id'] == claim['change_id']), None)
                require(change is not None and (claim['aspect_id'] is None or any(
                    a['aspect_id'] == claim['aspect_id'] for a in change['aspects'])), 'Claim refers to missing semantic change')
                claims[claim['claim_id']] = claim

        for search in [target.get('semantic_b_search'), *target.get('semantic_b_searches', {}).values()]:
            if search and search.get('comparison_id') is not None:
                require(search['comparison_id'] == pair['comparison_id'], 'Stale semantic search')
                sources = [edge['dependent_source'] for edge in search.get('verified_graph_edges', [])
                           if edge.get('dependent_source')]
                for candidate in [*sources, *search.get('candidates', [])]:
                    proposal = candidate.get('assessment')
                    if not proposal:
                        continue
                    require(proposal.get('needs_review') is True and not search.get('legal_impact_confirmed'),
                            'A retrieved candidate requires review')
                    if proposal.get('quote_b') or proposal.get('quote_change'):
                        origin = results[tid].get((search.get('seed') or {}).get('amendment_id'))
                        require(origin is not None and origin.get('text_diff'), 'Impact source is missing')
                        require(bool(proposal.get('quote_b')) and proposal['quote_b'] in candidate['quote'],
                                'B citation is missing')
                        from backend.app.change_analysis.candidate_impact import assessment_change, overlaps_change
                        history = search.get('history') or {}
                        basis, diff = assessment_change(origin, history)
                        require(bool(diff) and (not history.get('links') or
                                proposal.get('before_basis') == 'PROVISIONAL'), 'Invalid impact version')
                        require(any(overlaps_change(basis['amendment'][side + '_text'] or '',
                                                    proposal.get('quote_change') or '', key,
                                                    diff['changes'])
                                    for side, key in [('before', 'old'), ('after', 'new')]),
                                'Impact citation is outside the change')
    coverage = report['coverage']
    require(coverage['target_count'] == len(targets) and coverage['targets_with_diff'] == compared_targets, 'S coverage counts disagree')
    for entry in report['unresolved_amendments']:
        tid, aid = entry['target_id'], entry['amendment_id']
        if tid is None:
            require(aid is None, 'Unresolved target has amendment ID')
            continue
        require(tid in instructions and entry['instruction_id'] in instructions[tid], 'Unresolved instruction has no target source')
        if aid is not None:
            require(aid in results[tid] and results[tid][aid]['text_diff'] is None, 'Unresolved amendment points to completed or missing result')
    direct = report['direct_conclusion']
    expected = direct_report(targets, direct['conclusion'], report['unresolved_amendments'])
    require(direct == expected, 'S direct summary disagrees with target summaries')
    for claim in (direct['conclusion'] or {}).get('statements', []):
        require(claims.get(claim['claim_id']) == claim, 'S conclusion claim does not match target claim')
    for claim_id, decision in report['review_decisions'].items():
        require(claim_id in claims and decision in ('AGREE', 'REJECT'), 'Review decision refers to missing claim')
    for impact in report.get('indirect_impacts') or []:
        tid, aid = impact['target_id'], impact['amendment_id']
        require(tid in results and aid in results[tid], 'Indirect impact has no originating amendment')
    require(coverage['indirect_analysis'] != 'NOT_RUN' or report['indirect_impacts'] is None, 'Unrun indirect analysis must be null')
    if report['status'] == 'SUCCESS':
        require(not report['errors'] and not report['unresolved_amendments'] and coverage['direct_analysis'] == 'COMPLETE', 'S success has incomplete results')
    return report
