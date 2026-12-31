"""Keep the real period-controlling MA Form PC in ordinary EIN matches."""
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
from types import ModuleType, SimpleNamespace
import unittest

from deployment import ma_view_more_evidence as candidate

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'testing/fixtures/ma-submitted-period-original-20261231'


class SubmittedPeriodOriginal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = json.loads((FIXTURE / 'source.json').read_text(encoding='utf-8'))
        env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
        old = subprocess.check_output(['git', 'show',
            '2c3128e139a64fb948b97dc23c54925cffc1c3bf:deployment/ma_view_more_evidence.py'],
            cwd=ROOT, env=env, text=True)
        cls.prior = ModuleType('prior_ma_view_more')
        exec(compile(old, '<prior-deployed-ma-view-more>', 'exec'), cls.prior.__dict__)

    def source_run(self):
        source = self.source
        row = copy.deepcopy(source['row'])
        documents = []
        for role in ('listing', 'profile', 'form'):
            item = source[role]
            image = (FIXTURE / item['image']).read_bytes()
            self.assertEqual(hashlib.sha256(image).hexdigest(), source['provenance']['images'][item['image']])
            documents.append((item['url'], image, 'image', item['text'], 'image/png', 'Original native source'))
        record = {'name': row['matched_registry_name'], 'ein': row['ein'],
                  'ago_account': row['matched_registry_identifier']}
        run = SimpleNamespace(state='MA', ein='131624103', errors=[], documents=documents,
            ma_view_more_bindings={hashlib.sha256(d[1]).hexdigest():
                {'role': role, 'url': d[0], 'record': record}
                for role, d in zip(('main', 'detail'), documents[:2])},
            ma_formpc_bindings={hashlib.sha256(documents[2][1]).hexdigest():
                               copy.deepcopy(row['ma_filing_evidence'])})
        return run, documents, row

    def test_prior_discards_real_period_and_candidate_preserves_it(self):
        run, documents, row = self.source_run()
        self.assertFalse(row['ma_filing_evidence'].get('attachment_identity'))
        before = self.prior.select(run, documents, row)
        self.assertTrue(before)
        self.assertNotIn('Current Fiscal Period End Date', before[0][3])
        after = candidate.select(run, documents, row)
        self.assertEqual(len(after), 1)
        self.assertEqual(after[0][2], 'image_pages')
        self.assertIn('Current Fiscal Period End Date', after[0][3])
        self.assertIn(row['ma_filing_evidence']['period_end'], after[0][3])
        self.assertEqual(base64.b64decode(json.loads(after[0][1])[1]), documents[2][1])

    def test_missing_form_capture_cannot_substitute_charity_profile(self):
        run, documents, row = self.source_run()
        run.ma_formpc_bindings.clear()
        self.assertEqual(candidate.select(run, documents, row), [])
        self.assertIn('MA_selected_form_pc_original_unavailable', run.errors)

    def test_wrong_account_or_period_cannot_reuse_another_form(self):
        for field, wrong in [('ago_account', '999999'), ('period_end', '12/31/2025')]:
            with self.subTest(field=field):
                run, documents, row = self.source_run()
                row['ma_filing_evidence'][field] = wrong
                self.assertEqual(candidate.select(run, documents, row), [])

    def test_existing_attachment_bound_path_retains_original(self):
        run, documents, row = self.source_run()
        row['ma_filing_evidence']['attachment_identity'] = True
        self.assertEqual(candidate.select(run, documents, row)[0][1],
                         self.prior.select(run, documents, row)[0][1])


if __name__ == '__main__':
    unittest.main()
