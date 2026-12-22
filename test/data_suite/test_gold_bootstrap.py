import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import unittest
from unittest.mock import patch

from data.gold.evaluate import evaluate
from data.gold.eval.metrics import bootstrap
from data.gold.eval.layers.detection import aggregate, scores


class BootstrapTests(unittest.TestCase):
    def test_whole_cases_weighted_by_counts(self):
        one = scores([dict(group='MATCH', strict=True)], 1)
        two = scores([dict(group='MISSED', strict=False)]*3, 0)
        self.assertEqual(aggregate([one, two])['loose.recall'], .25)
        ci = bootstrap({'a': one, 'b': two}, aggregate, samples=200, seed=8)
        self.assertEqual(ci, bootstrap({'b': two, 'a': one}, aggregate, samples=200, seed=8))
        self.assertLess(ci['intervals']['loose.precision']['defined'], 200)
        self.assertEqual(ci['intervals']['loose.recall']['defined'], 200)

    def test_zero_denominator(self):
        ci = bootstrap({'a': scores([], 0)}, aggregate, samples=20, seed=7)
        self.assertEqual(ci['intervals']['strict.f1'], dict(low=None, high=None, defined=0))

    def test_preview_without_remote_main_keeps_actual_head(self):
        with TemporaryDirectory() as tmp, patch('data.gold.evaluate.load_groups', return_value={}):
            root = Path(tmp)

            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True).strip()

            git('init', '-q')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.org',
                'commit', '-q', '--allow-empty', '-m', 'base')
            base = git('rev-parse', 'HEAD')
            with patch('data.gold.evaluate.ROOT', root):
                preview = evaluate(root, include_drafts=True)
                self.assertIsNone(preview['main_sha'])
                self.assertEqual(preview['evaluated_sha'], base)
                git('update-ref', 'refs/remotes/origin/main', base)
                git('-c', 'user.name=Test', '-c', 'user.email=test@example.org',
                    'commit', '-q', '--allow-empty', '-m', 'change')
                preview = evaluate(root, include_drafts=True)
                self.assertEqual(preview['main_sha'], base)
                self.assertEqual(preview['evaluated_sha'], git('rev-parse', 'HEAD'))
                self.assertNotEqual(preview['evaluated_sha'], base)

    def test_split_isolation_and_invalid_splits(self):
        with TemporaryDirectory() as tmp, patch('data.gold.evaluate.load_groups',
                                                  return_value={'a': [], 'b': []}):
            root = Path(tmp)
            (root/'b').mkdir()
            (root/'b/gold.json').write_text('{"directives":[]}')
            for dev, test in [(['a'], []), (['b'], ['b']), ([], ['b', 'b']), (['a'], ['b'])]:
                (root/'eval_config.json').write_text(json.dumps({'splits': dict(dev=dev, test=test)}))
                if dev == ['a'] and test == ['b']:
                    result = evaluate(root, include_drafts=True, predict=lambda *a, **kw: [], split='test')
                    self.assertEqual(result['cases'], ['b'])
                else:
                    with self.assertRaises(ValueError):
                        evaluate(root, include_drafts=True, split='test')
