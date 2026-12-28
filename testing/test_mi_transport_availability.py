"""Observed Michigan EIN transport failure stays distinct from an empty search."""
import ast
import copy
import json
from pathlib import Path
import subprocess
import unittest

from deployment.source_availability import apply, classify

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'testing/fixtures/mi-transport-20261228/observed.json'


class MichiganTransportAvailability(unittest.TestCase):
    def test_observed_first_pass_and_recovery(self):
        case = json.loads(FIXTURE.read_bytes())
        scope = {}
        source = subprocess.check_output(
            ['git', 'show', '6b785be:deployment/source_availability.py'], cwd=ROOT
        ).decode('utf8')
        exec(compile(source, 'prior-ACL-source-availability', 'exec'), scope)
        for original in case['rows']:
            self.assertIsNone(scope['classify'](copy.deepcopy(original)))
            actual = apply(copy.deepcopy(original))
            self.assertEqual(actual['status'], 'Site Not Reachable')
            self.assertFalse(actual['success'])
            self.assertEqual(actual['reason_code'], 'MI_EIN_TRANSPORT_TIMEOUT')
            self.assertEqual(actual['source_attempts'], original['source_attempts'])
            self.assertEqual(actual['source_availability']['kind'], 'transport_error')
            self.assertFalse(actual['source_availability']['terminal'])
            self.assertEqual(apply(copy.deepcopy(actual)), actual)

    def test_identity_completed_result_and_other_states_are_unchanged(self):
        row = json.loads(FIXTURE.read_bytes())['rows'][0]
        for changes in [
            {'state': 'NC'}, {'state': 'AR'}, {'success': True},
            {'status': 'Not Registered'}, {'reason_code': 'MI_EIN_EMPTY_NAME_BUDGET_EXHAUSTED'},
            {'reason_code': 'STATE_RESPONSE_UNREADABLE'}, {'reason_code': 'PARSER_ERROR'},
            {'confirmation_required': True}, {'matched_registry_identifier': '12345'},
            {'identity_review': {'candidates': [{'id': '1'}]}},
        ]:
            with self.subTest(changes=changes):
                original = copy.deepcopy(row) | changes
                self.assertEqual(apply(copy.deepcopy(original)), original)

    def test_scope_is_only_one_classification_branch(self):
        prior = ast.parse(subprocess.check_output(
            ['git', 'show', '6b785be:deployment/source_availability.py'], cwd=ROOT
        ).decode('utf8'))
        current = ast.parse((ROOT/'deployment/source_availability.py').read_text(encoding='utf8'))
        fn = next(n for n in current.body if isinstance(n, ast.FunctionDef) and n.name == 'classify')
        loop = next(n for n in fn.body if isinstance(n, ast.For))
        branch = loop.body.pop(0)
        self.assertIn('MI_EIN_TRANSPORT_TIMEOUT', ast.unparse(branch))
        self.assertEqual(ast.dump(prior), ast.dump(current))


if __name__ == '__main__':
    unittest.main()
