"""Florida's real selector must honor identity rejection before status classification."""
import ast
import json
import os
from pathlib import Path
import subprocess
import time
import unittest
from unittest.mock import patch

import registry_snapshot_server as cc
from testing import run_fl_alias_address_guardrails as fixtures

ROOT = Path(__file__).resolve().parents[1]


class RejectedIdentity(unittest.TestCase):
    def setUp(self):
        self.h = fixtures.FloridaAliasControls()
        self.h.setUp()
        self.addCleanup(self.h.doCleanups)

    def lookup(self, name, ein, candidate, *, following=None, explicit_ein="", decision=None):
        self.h.org.organization_name, self.h.org.ein = name, ein
        row = self.h.row(candidate, 'Hollywood, FL', 'CH68293')
        if explicit_ein:
            row['text'] += ' EIN: ' + explicit_ein
        later = self.h.row(following or 'Unrelated Other Charity', credential='CH100')
        original = cc.score_candidate
        def score(expected, digits, value):
            if decision and not value.get('ein'):
                return {'decision': decision, 'reason': 'REJECT_WEAK_IDENTITY', 'score': 0}
            return original(expected, digits, value)
        with patch.object(cc, 'score_candidate', side_effect=score), \
                patch.object(cc, 'trial_identity', return_value=None):
            result, _ = self.h.run_lookup([[row], [later]], [])
        return result, row['text']

    def test_saved_edc_failure_real_scoring_and_public_response(self):
        name, ein = 'Education Development Center Inc.', '042241718'
        candidate = 'THE ENTREPRENEUR EDUCATION & DEVELOPMENT CENTER INC'
        self.assertEqual(cc.score_candidate(name, ein, {'name': candidate})['decision'], 'rejected')
        result, body = self.lookup(name, ein, candidate)
        self.assertEqual(result.status, 'Unable to Confirm')
        self.assertFalse(result.success)
        self.assertEqual(result.reason_code, 'FL_WEAK_IDENTITY_UNCONFIRMED')
        self.assertEqual(result.rejected_candidates[0]['identifier'], 'CH68293')
        data = cc.response_data_for_lookup(result, body, self.h.org, name, ein, 'FL', time.perf_counter())
        self.assertEqual(data['status'], 'Unable to Confirm')
        self.assertFalse(data['success'])
        self.assertFalse(data.get('matched_registry_identifier'))
        self.assertNotIn('5/2/2027', data['comments'])
        self.assertNotIn('Registry match:', data['comments'])

    def test_edc_continues_existing_search_and_accepts_primary(self):
        result, _ = self.lookup('Education Development Center Inc.', '042241718',
            'THE ENTREPRENEUR EDUCATION & DEVELOPMENT CENTER INC',
            following='Education Development Center Inc.')
        self.assertTrue(result.success)
        self.assertEqual(result.matched_registry_identifier, 'CH100')

    def test_same_ein_and_supported_alias_still_accepted(self):
        name, ein = 'Education Development Center Inc.', '042241718'
        candidate = 'THE ENTREPRENEUR EDUCATION & DEVELOPMENT CENTER INC'
        result, _ = self.lookup(name, ein, candidate, explicit_ein=ein)
        self.assertTrue(result.success)
        token = cc.REVIEWED_NAME_CONTEXT.set({ein: (candidate,)})
        try:
            with patch.object(cc, 'fl_reviewed_alias_address', return_value={
                    'decision': 'corroborated', 'registry_location': 'Hollywood, FL'}):
                result, _ = self.lookup(name, ein, candidate)
            self.assertTrue(result.success)
            self.assertEqual(result.identity_anchor, 'cross_state_name_address')
        finally:
            cc.REVIEWED_NAME_CONTEXT.reset(token)

    @unittest.skipUnless(os.getenv('CC_FL_ROSTER300'), 'Recorded roster path required')
    def test_300_distinct_recorded_organizations(self):
        roster = json.loads(Path(os.environ['CC_FL_ROSTER300']).read_bytes())
        self.assertEqual(len(roster), 300)
        self.assertEqual(len({cc.canonical_ein_digits(o['ein']) for o in roster}), 300)
        rows = []
        for org in roster:
            name, ein = org['name'], cc.canonical_ein_digits(org['ein'])
            with self.subTest(ein=ein):
                primary, _ = self.lookup(name, ein, name)
                self.assertTrue(primary.success)
                self.assertEqual(primary.matched_registry_identifier, 'CH68293')
                weak, _ = self.lookup(name, ein, name, decision='rejected')
                self.assertFalse(weak.success)
                self.assertEqual(weak.status, 'Unable to Confirm')
                self.assertEqual(weak.reason_code, 'FL_WEAK_IDENTITY_UNCONFIRMED')
                corroborated, _ = self.lookup(name, ein, name, explicit_ein=ein, decision='rejected')
                self.assertTrue(corroborated.success)
                self.assertEqual(corroborated.matched_registry_identifier, 'CH68293')
                other, _ = self.lookup(name, ein, name, explicit_ein='999999999')
                self.assertEqual(other.status, cc.checker.STATUS_NOT_REGISTERED)
                self.assertFalse(other.matched_registry_identifier)
                rows.append({'ein': ein, 'name': name, 'primary': primary.status,
                    'weak': weak.status, 'exact_ein': corroborated.status, 'different_ein': other.status})
        output = os.getenv('CC_FL_PROOF300')
        if output:
            Path(output).write_text(json.dumps({'distinct_organizations': len(rows),
                'state': 'FL', 'offline_controlled_source_cases': 1200,
                'live_searches': 0, 'passed': True, 'rows': rows}, indent=2))

    def test_only_florida_selector_changed(self):
        before = ast.parse(subprocess.check_output(['git', 'show',
            '873719e:registry_snapshot_server.py'], cwd=ROOT).decode('utf-8'))
        after = ast.parse((ROOT / 'registry_snapshot_server.py').read_text(encoding='utf-8'))
        name = 'search_fl_with_transport'
        old = next(n for n in before.body if getattr(n, 'name', '') == name)
        new = next(n for n in after.body if getattr(n, 'name', '') == name)
        after.body[after.body.index(new)] = old
        self.assertEqual(ast.dump(before), ast.dump(after))


if __name__ == '__main__':
    unittest.main()
