"""Offline contract and source checks for DATA-B2."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import unittest
from collections import defaultdict

from backend.app.document_processing.parser.legal_structure_parser import parse_docx
from backend.app.document_processing.document_adapter import adapt_documents
from backend.app.schemas.report_validation import validate_amendment

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT/'data/gold'
sys.path.insert(0, str(ROOT/'data/legal-dataset-study'))
try:
    from find_gold_candidates import triples, rank
finally:
    sys.path.pop(0)
from data.gold.evaluate_linker import compare_text, diagnose, measure, summarize, without_notes


class LinkerDiagnostics(unittest.TestCase):
    def setUp(self):
        self.item = dict(amendment_id='x', operation='AMEND', target_locator='Điều 1',
                         instruction={'source_refs':['block:1']}, before_text='30 ngày',
                         after_text='15 ngày', applicability='APPLIES', review_reason='')
        self.gold = {'directives':[self.item]}
        self.pred = dict(self.item, locator='Điều 1')

    def test_conflict_keeps_before_without_scoring_after(self):
        self.gold['after_review'] = {'x': {'basis': 'CONFLICT'}}
        records, _ = diagnose(self.gold, [dict(self.pred, after_text='khác')])
        self.assertNotIn('after', records[0])
        result = summarize(records)['AMEND']
        self.assertEqual(result['denominators'], {'before': 1, 'after': 0})
        self.assertEqual((result['before'], result['unit_matches']), (1, 0))

    def test_instruction_and_consolidated_comparisons_are_distinct(self):
        self.item['instruction']['quote'] = '“10 ngày”'
        self.gold['after_review'] = {'x': {'basis': 'S', 'start': 1, 'end': 8}}
        records, _ = diagnose(self.gold, [dict(self.pred, after_text='10 ngày')])
        self.assertTrue(records[0]['after']['match'])
        self.assertFalse(records[0]['vbhn_comparison']['match'])
        self.assertEqual(self.item['after_text'], '15 ngày')

    def test_reviewed_source_spans(self):
        for case in ('case_001', 'case_004'):
            gold = json.loads((GOLD/case/'gold.json').read_bytes())
            for key, rule in gold['after_review'].items():
                item = next(d for d in gold['directives'] if d['amendment_id'] == key)
                q = item['instruction']['quote']
                self.assertEqual(q[rule['start']:rule['end']], q.split('“', 1)[1].rsplit('”', 1)[0])

    def test_failure_types(self):
        for changes, errors in [
            ({}, []),
            ({'operation':'ADD'}, ['WRONG_OPERATION']),
            ({'locator':'Điều 2'}, ['WRONG_TARGET']),
            ({'before_text':None}, ['WRONG_BEFORE']),
            ({'after_text':'16 ngày'}, ['WRONG_AFTER']),
            ({'before_text':'', 'after_text':None}, ['WRONG_BEFORE','WRONG_AFTER']),
            ({'instruction':{'source_refs':['block:8']}}, ['MISSED_INSTRUCTION']),
        ]:
            with self.subTest(changes=changes):
                records, _ = diagnose(self.gold, [dict(self.pred, **changes)])
                self.assertEqual(records[0]['errors'], errors)

    def test_reserve_exact_match_and_count_unexpanded_target(self):
        second = dict(self.item, amendment_id='y', target_locator='Điều 2')
        self.gold['directives'].append(second)
        records, extras = diagnose(self.gold, [dict(self.pred, locator='Điều 2')])
        self.assertEqual({r['id']:r['errors'] for r in records}, {'x':['MISSING_TARGET'], 'y':[]})
        self.assertFalse(extras)

    def test_add_and_repeal_score_only_the_changed_unit(self):
        for op, side, other in [('ADD','after','before'), ('REPEAL','before','after')]:
            with self.subTest(operation=op):
                item = dict(self.item, operation=op, context={'general_context':'x'*15000})
                item[other+'_text'] = None
                pred = dict(self.pred, operation=op)
                records, _ = diagnose({'directives':[item]}, [pred])
                summary = summarize(records)[op]
                self.assertEqual(summary['unit_matches'], 1)
                self.assertIsNone(summary[other])
                self.assertNotIn(other, records[0])
                pred[side+'_text'] = 'khác'
                records, _ = diagnose({'directives':[item]}, [pred])
                self.assertEqual(records[0]['errors'], ['WRONG_'+side.upper()])

    def test_unconfirmed_note_is_not_removed(self):
        self.gold['pending_editorial_notes'] = {'x':[dict(offset=1,marker='5')]}
        records, _ = diagnose(self.gold, [dict(self.pred, after_text='1 ngày')])
        self.assertEqual(records[0]['errors'], ['WRONG_AFTER'])

    def test_editorial_spans_only(self):
        notes = [dict(offset=2, marker='[3]')]
        self.assertTrue(compare_text('1.[3] 30 ngày', '1. 30 ngày', notes)['match'])
        self.assertFalse(compare_text('1.[3] 30 ngày', '1. 3 ngày', notes)['match'])
        self.assertFalse(compare_text('1.[3] 30 ngày', '1. 30 ngày')['match'])
        self.assertTrue(compare_text('54. Thu', '5. Thu', [dict(offset=1,marker='4')])['match'])
        self.assertFalse(compare_text('54. Thu', '5. Thu')['match'])
        with self.assertRaises(ValueError):
            without_notes('1.[4] 30 ngày', notes)


class GoldCases(unittest.TestCase):
    def test_civil_base_has_priority(self):
        meta = {i:dict(loai_van_ban='Thông tư',so_ky_hieu=i) for i in 'abcdef'}
        ranked = rank([('a','b','c'),('d','e','f')],meta,{'b':5},{'d'})
        self.assertEqual(ranked[0][:3], ['d','e','f'])

    def test_pilot_targets_and_context(self):
        def items(case):
            return json.loads((GOLD/case/'gold.json').read_text(encoding='utf8'))['directives']
        for case in ('case_002','case_003','case_004'):
            targets = defaultdict(list)
            for item in items(case):
                targets[tuple(item['instruction']['source_refs'])].append(item['target_locator'])
            self.assertTrue(any(len(group)>1 for group in targets.values()))
            for group in targets.values():
                self.assertEqual(len(group), len(set(group)))
        addition = items('case_003')[0]
        self.assertGreater(len(addition['context']['evidence'][1]['quote']), 12000)
        self.assertTrue(addition['after_text'].startswith('1b.'))
        self.assertLess(len(addition['after_text']), 12000)
        self.assertNotIn('\n2.', addition['after_text'])

    def test_exactly_one_amendment(self):
        meta = {k:dict(loai_van_ban='Văn bản hợp nhất' if k=='v' else 'Thông tư',
                       so_ky_hieu=k) for k in ('v','01','02','03')}
        edges = [dict(source_id='v',target_id=k,relation='CONSOLIDATES') for k in ('01','02','03')]
        changes = [dict(source_id='02',target_id='01',relation='AMENDS')]
        self.assertEqual(list(triples(edges[:2]+changes, [], meta)), [('01','02','v')])
        self.assertEqual(list(triples(edges+changes, [], meta)), [])
        self.assertEqual(list(triples(edges[:2]+changes, edges[2:], meta)), [])
        self.assertEqual(list(triples(edges[:2], [], meta)), [])
        self.assertEqual(rank([('01','02','v')],meta,{'02':3})[0][-1], 1)

    def test_no_duplicate_credit_or_cross_case_match(self):
        key = ('a','ADD','Điều 1 / khoản 2')
        result = measure([key,('b',*key[1:])],[key,key])
        self.assertEqual(result['by_operation']['ADD']['precision'], .5)
        self.assertEqual(result['by_operation']['ADD']['recall'], .5)
        self.assertEqual(result['missed'][0][0], 'b')

    def test_manifest_sources_and_labels(self):
        with (ROOT/'data/manifest.csv').open(encoding='utf-8-sig', newline='') as source:
            fields = next(csv.reader(source))
        grouped = defaultdict(dict)
        with (GOLD/'manifest.csv').open(encoding='utf-8-sig', newline='') as source:
            reader = csv.DictReader(source)
            self.assertEqual(reader.fieldnames, fields)
            for row in reader:
                case = row['pair_id']
                self.assertRegex(case, r'^case_\d+$')
                key = row['document_id']
                self.assertNotIn(key, grouped[case])
                grouped[case][key] = row
                name = 'gold.json' if key=='gold' else key+'.docx'
                path = GOLD/case/name
                self.assertEqual(row['local_path'], path.relative_to(ROOT).as_posix())
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row['sha256'])
                self.assertIn(row['review_status'], ('UNREVIEWED','REVIEWED'))
                annotator, reviewer = (row[k].strip().casefold() for k in ('annotator','reviewer'))
                self.assertTrue(annotator)
                if reviewer or row['review_status']=='REVIEWED':
                    self.assertTrue(reviewer)
                    self.assertNotEqual(annotator, reviewer)
        self.assertTrue(grouped)
        self.assertEqual(set(grouped), {p.name for p in GOLD.glob('case_*') if p.is_dir()})
        seen = set()
        for case, records in grouped.items():
            with self.subTest(case=case):
                self.assertEqual(set(records), {'v1','s','vbhn','gold'})
                self.assertEqual(len({(r['annotator'],r['reviewer'],r['review_status'])
                                      for r in records.values()}),1)
                folder = GOLD/case
                gold = json.loads((folder/'gold.json').read_text(encoding='utf8'))
                self.assertEqual(gold['case_id'], case)
                roles = ('v1','s','vbhn')
                trio = tuple(gold['sources'][r]['id'] for r in roles)
                self.assertEqual(len(set(trio)), 3)
                self.assertNotIn(trio, seen)
                seen.add(trio)
                parsed = [parse_docx(folder/f'{r}.docx', document_id=r) for r in roles]
                boundary = adapt_documents(parsed)
                body = ''.join(b['text'] for b in boundary.documents['vbhn']['blocks'])
                for role in roles:
                    self.assertEqual(gold['sources'][role]['number'], records[role]['document_number'])
                    self.assertTrue(records[role]['parent_files'].endswith(':'+gold['sources'][role]['id']))
                    if role != 'vbhn':
                        number = records[role]['document_number']
                        self.assertIn(''.join(number.split()).casefold(), ''.join(body.split()).casefold())
                self.assertTrue(gold['directives'])
                by_id = {d['amendment_id']:d for d in gold['directives']}
                for category in ('editorial_notes', 'pending_editorial_notes'):
                    for key, spans in gold.get(category, {}).items():
                        without_notes(by_id[key]['after_text'], spans)
                if records['gold']['review_status']=='REVIEWED':
                    self.assertFalse(gold.get('pending_editorial_notes'))
                for key, block in gold.get('instruction_blocks', {}).items():
                    self.assertIn(block, by_id[key]['instruction']['source_refs'])
                self.assertEqual(len({d['amendment_id'] for d in gold['directives']}), len(gold['directives']))
                for item in gold['directives']:
                    validate_amendment(item, boundary.documents, boundary.clauses)
                    self.assertRegex(item['target_locator'], r'^Điều \w+(?: / khoản \w+)?(?: / điểm [\w.]+)?$')
                    evidence = {e['document_id']:e['quote'] for e in item['evidence']}
                    op = item['operation']
                    self.assertEqual(item['before_text'], None if op=='ADD' else evidence['v1'])
                    self.assertEqual(item['after_text'], None if op=='REPEAL' else evidence['vbhn'])
                    if op=='REPEAL':
                        self.assertEqual(item['after_basis'], 'ABSENT')
                    if op in ('ADD','REPEAL'):
                        context = {e['document_id']:e['quote'] for e in item['context']['evidence']}
                        for role in ('v1','vbhn'):
                            self.assertIn(evidence[role], context[role])
                            article = item['target_locator'].split(' / ')[0]
                            if role == 'v1' and op == 'ADD' and article == item['target_locator']:
                                # A wholly new article is absent in V1. The originals
                                # on each side, not a nonexistent title, prove the gap.
                                order = lambda label: (int(re.match(r'\d+', label).group()),
                                                       re.sub(r'^\d+', '', label).casefold())
                                added = article.split()[1]
                                v1_labels = {node['label'] for node in parsed[0]['articles']}
                                self.assertNotIn(added, v1_labels)
                                heads = re.findall(r'(?im)^\s*Điều\s+(\d+\w*)\.', context[role])
                                self.assertTrue(all(label in v1_labels for label in heads))
                                self.assertTrue(any(order(label) < order(added) for label in heads))
                                self.assertTrue(any(order(label) > order(added) for label in heads))
                            else:
                                self.assertRegex(context[role], r'^' + re.escape(article) + r'(?:\.|\s|$)')
                    self.assertNotEqual(item['before_text'], item['after_text'])
                    self.assertEqual(item['instruction']['quote'], evidence['s'])
                    if item['after_basis']=='QUOTED':
                        self.assertIn(item['after_text'], evidence['s'])
                    if records['gold']['review_status']=='REVIEWED':
                        self.assertFalse(item['needs_review'])
