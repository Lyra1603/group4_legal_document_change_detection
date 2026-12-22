import unittest

from data.gold.evaluate import HERE, evaluate


class ManifestNumberTests(unittest.TestCase):
    def numbers(self, **options):
        seen = []

        def predict(folder, *, verified_base_number=None):
            seen.append(verified_base_number)
            return []

        report = evaluate(HERE/'drafts', include_drafts=True, predict=predict, split='test', **options)
        return report['base_number_source'], seen

    def test_drafts_get_the_recorded_v1_number_only_on_request(self):
        source, seen = self.numbers()
        self.assertIsNone(source)
        self.assertEqual(set(seen), {None})
        source, seen = self.numbers(manifest_numbers=True)
        self.assertEqual(source, 'draft_v1_manifest')
        self.assertTrue(seen and all(seen))
