"""Recorded failures plus supplemental guards; never a 100-organization gate."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import me_alias_review, source_visual_adapters

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'testing/fixtures/post100-20261224'


def prior_function(path, name, scope):
    source = subprocess.check_output(['git', 'show', 'ce001f7:' + path], cwd=ROOT,
                                     text=True, encoding='utf-8')
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name)
    namespace = dict(scope)
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'recorded-prior-build', 'exec'), namespace)
    return namespace[name]


class RecordedFailures(unittest.TestCase):
    def test_three_independent_ca_reporting_exempt_panels(self):
        cases = json.loads((FIXTURES / 'ca-reporting-exempt-sources.json').read_bytes())
        self.assertEqual(len({c['ein'] for c in cases}), 3)
        old = prior_function('deployment/source_visual_adapters.py', 'ca_registration_without_expiration',
                             vars(source_visual_adapters))
        for case in cases:
            with self.subTest(ein=case['ein']):
                raw = (FIXTURES / case['file']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['sha256'])
                text = raw.decode('utf-8')
                args = (text, case['name'], case['number'])
                self.assertFalse(old(*args, identity=case['identity']))
                self.assertTrue(source_visual_adapters.ca_registration_without_expiration(*args, identity=case['identity']))
                self.assertFalse(source_visual_adapters.ca_registration_without_expiration(*args))
                wrong = [*case['identity']]
                wrong[0] += '9'
                self.assertFalse(source_visual_adapters.ca_registration_without_expiration(*args, identity=wrong))

    def test_additional_independent_me_notice_headings(self):
        cases = json.loads((FIXTURES / 'me-notice-additional-sources.json').read_bytes())
        old = prior_function('deployment/me_alias_review.py', 'bound_legal_name', vars(me_alias_review))
        self.assertEqual(len({c['credential'] for c in cases}), 2)
        for case in cases:
            with self.subTest(credential=case['credential']):
                raw = (FIXTURES / case['file']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['sha256'])
                text = raw.decode('utf-8', errors='replace')
                self.assertIn('disciplinary action', old(master, text, case['name'], case['credential']))
                self.assertEqual(me_alias_review.bound_legal_name(master, text, case['name'], case['credential']), case['name'])

    def test_me_notice_is_separate_from_the_source_legal_heading(self):
        source = (FIXTURES / 'me-chicago-detail.html').read_text(encoding='utf-8')
        old = prior_function('deployment/me_alias_review.py', 'bound_legal_name', vars(me_alias_review))
        self.assertIn('disciplinary action', old(master, source, 'CHICAGO COMMUNITY FOUNDATION', 'CO5410'))
        self.assertEqual(me_alias_review.bound_legal_name(master, source, 'CHICAGO COMMUNITY FOUNDATION', 'CO5410'),
                         'CHICAGO COMMUNITY FOUNDATION')
        self.assertIn('disciplinary action', source)
        self.assertEqual(me_alias_review.bound_legal_name(master, source, 'CHICAGO COMMUNITY FOUNDATION', 'CO999999'), '')
        duplicate = source.replace('<h2 class="Name">', '<h2 class="Name">Unrelated</h2><h2 class="Name">', 1)
        ambiguous = me_alias_review.bound_legal_name(master, duplicate, 'CHICAGO COMMUNITY FOUNDATION', 'CO5410')
        self.assertEqual(ambiguous, old(master, duplicate, 'CHICAGO COMMUNITY FOUNDATION', 'CO5410'))
        self.assertNotEqual(ambiguous, 'CHICAGO COMMUNITY FOUNDATION')


    def test_nc_observed_denied_application_can_supply_original_evidence_only(self):
        raw = json.loads((FIXTURES / 'nc-mount-auburn-search.json').read_bytes())['evidence']['rows'][0]
        with patch.object(master, 'trial_identity', return_value={'permanent_staging': True}):
            card = master.nc_charity_record_evidence(raw, search_card=True)
            old = prior_function('registry_snapshot_server.py', 'nc_application_detail_allowed', vars(master))
            self.assertFalse(old(card))
            self.assertTrue(master.nc_application_detail_allowed(card))
            self.assertEqual(card['status'], 'Unable to Confirm')
            self.assertTrue(card['unissued_application'])
            self.assertEqual(card['identifier'], 'NCAPP-19986054')
            self.assertFalse(master.nc_application_detail_allowed({**card, 'unissued_application': False}))


if __name__ == '__main__':
    unittest.main()
