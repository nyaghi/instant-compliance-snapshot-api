"""Original NC denied profiles through collectors, signing and comments UI."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from testing.replay_nc_source_bundle import run


class DeniedOriginals(unittest.TestCase):
    def test_three_distinct_original_sources_keep_their_signed_originals(self):
        root = Path(__file__).parent / 'fixtures/post100-20261224/nc-denied'
        cases = sorted(root.iterdir())
        self.assertEqual(len({json.loads((p / 'CASE.json').read_bytes())['ein'] for p in cases}), 3)
        with tempfile.TemporaryDirectory() as temp:
            for original in cases:
                with self.subTest(case=original.name):
                    target = Path(temp) / original.name
                    shutil.copytree(original, target)
                    self.assertTrue(run(target))
                    report = json.loads((target / 'LOCAL-REPLAY.json').read_bytes())
                    self.assertEqual(report['source_input_mutations'], [])
                    self.assertEqual(report['final_result']['status'], 'Unable to Confirm')
                    self.assertTrue(report['comments_evidence_link_checked'])
                    self.assertTrue(report['final_result']['evidence_url'])


if __name__ == '__main__':
    unittest.main()
