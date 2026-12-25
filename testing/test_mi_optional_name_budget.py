"""Completed primary EIN negatives survive the optional name time limit."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import registry_snapshot_server as m

ROOT = Path(__file__).parent / 'fixtures/mi-optional-budget-20261225'


class OptionalBudget(unittest.TestCase):
    def run_limit(self, case, *, proof=True, other_identity=False, elapsed=20.01,
                  confirm=False, candidate=False, function=None):
        org = m.checker.Organization(case['organization']['name'], case['organization']['ein'])
        clock = [100.0]
        identity = (org.organization_name, m.canonical_ein_digits(org.ein))
        page = Mock()
        page._cc_mi_lookup_deadline = 200.0
        page._cc_mi_search_progress = {
            'identity': identity, 'completed_ein_identity': ('other', identity[1]) if other_identity else identity,
            'completed_exact_ein_empty': proof,
        }

        def open_form(_):
            if not candidate:
                clock[0] += elapsed
                raise TimeoutError('Recorded optional source response limit')
            return True

        def selection(*args, **kwargs):
            clock[0] += elapsed
            raise TimeoutError('Candidate identity remains unresolved')

        from contextlib import nullcontext
        page.expect_navigation.return_value = nullcontext()
        module = SimpleNamespace(MI_SEARCH_URL='https://www.ag.state.mi.us/CharitableTrust/frmDefault.aspx',
            open_search_form=open_form, find_results_frame=lambda _: Mock(),
            body_text=lambda *args, **kwargs: '1 record(s) found', format_ein=m.format_ein)
        with patch.object(m, 'state_extension_module', return_value=module), \
                patch.object(m, 'patch_mi_module_for_fast_lookups'), \
                patch.object(m, 'mi_name_fallback_queries', return_value=[org.organization_name]), \
                patch.object(m.time, 'perf_counter', side_effect=lambda: clock[0]), \
                patch.object(m, 'mi_choose_result_link', side_effect=selection):
            if function:
                for key in ('state_extension_module', 'patch_mi_module_for_fast_lookups',
                            'mi_name_fallback_queries', 'mi_choose_result_link'):
                    function.__globals__[key] = getattr(m, key)
            return (function or m.search_mi_name_fallback)(page, org, confirm_ein=confirm)

    def cases(self):
        return json.loads((ROOT/'PROVENANCE.json').read_text(encoding='utf-8'))

    def test_three_original_negatives_fail_prior_and_preserve_candidate_primary(self):
        old = subprocess.check_output(['git', 'show', '89eb172:registry_snapshot_server.py']).decode('utf-8')
        node = next(n for n in ast.parse(old).body if isinstance(n, ast.FunctionDef) and n.name == 'search_mi_name_fallback')
        namespace = dict(vars(m))
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'prior-ABU', 'exec'), namespace)
        for case in self.cases():
            with self.subTest(ein=case['organization']['ein']):
                raw = (ROOT/case['fixture']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['sha256'])
                response = SimpleNamespace(text=raw.decode('utf-8'), status_code=case['http'],
                                           url=case['source_url'], history=[])
                self.assertTrue(m.mi_http_completed_ein_empty(response, m.format_ein(case['organization']['ein'])))
                self.assertEqual(m.public_status(self.run_limit(case, function=namespace[node.name])), 'Unable to Confirm')
                result = self.run_limit(case)
                self.assertEqual(m.public_status(result), 'Not Registered')
                self.assertTrue(result.success)
                self.assertEqual(result.reason_code, 'MI_EIN_EMPTY_NAME_BUDGET_EXHAUSTED')
                self.assertIn('remaining name searches were not completed', result.source_note)
                comment = m.comments_for_result(result, '', 'Not Registered')
                self.assertIn('completed EIN search', comment)
                self.assertIn('20-second', comment)
                self.assertFalse(m.mi_transient_lookup_result({
                    'status': 'Not Registered', 'reason_code': result.reason_code,
                    'source_note': result.source_note, 'raw_status_text': result.raw_status_text}))

    def test_missing_proof_wrong_input_early_failure_and_required_ein_stay_inconclusive(self):
        case = self.cases()[0]
        for options in ({'proof': False}, {'other_identity': True}, {'elapsed': 1}, {'confirm': True, 'elapsed': 40}):
            with self.subTest(options=options):
                result = self.run_limit(case, **options)
                self.assertFalse(result.success)
                self.assertNotEqual(m.public_status(result), 'Not Registered')

    def test_known_candidate_timeout_never_becomes_a_negative(self):
        result = self.run_limit(self.cases()[0], candidate=True)
        self.assertFalse(result.success)
        self.assertNotEqual(m.public_status(result), 'Not Registered')


if __name__ == '__main__':
    unittest.main()
