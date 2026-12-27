"""Three original Arkansas Open records; identity evidence is not filing standing."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from bs4 import BeautifulSoup
import registry_snapshot_server as m
from deployment.ar_open_evidence import preserves_identity

FIXTURES = Path(__file__).parent/'fixtures/ar-open-evidence-20261227'
SOURCES = json.loads((FIXTURES/'manifest.json').read_text())


def original_result(source):
    html = (FIXTURES/source['html']).read_bytes()
    assert hashlib.sha256(html).hexdigest() == source['html_sha256']
    rows = []
    for tr in BeautifulSoup(html, 'html.parser').select('table tbody tr'):
        cells = [td.get_text(' ', strip=True) for td in tr.select('td')]
        if len(cells) == 4 and cells[2] == 'Open':
            rows.append(dict(zip(('name', 'type', 'status', 'registration_date'), cells)))
    assert len(rows) == 1
    row = rows[0]
    row['name'] = m.structured_registry_name(row['name'], source['name'], source['ein'])
    profile = json.loads((FIXTURES/source['profile']).read_text())
    with patch.object(m, 'public_profile_for_ein', return_value=profile):
        row['_cc_identity'] = m.ar_candidate_identity(row, source['name'],
            m.organization_match_target_variants(source['name'], source['ein']), source['ein'])
    result = m.checker.StateResult(source['name'], source['ein'], 'AR', 'Unable to Confirm', source['source_url'])
    result.success = False
    result.status_reason = 'AR_OPEN_STANDING_UNVERIFIED'
    result.matched_registry_name = row['name']
    result.raw_status_text = f"Type: {row['type']} | Status: {row['status']} | Registration Date: {row['registration_date']}"
    result._cc_ar_open_row = row
    result._cc_ar_open_query = source['query']
    result._cc_ar_open_binding = (source['ein'], row['name'], result.raw_status_text, result.source_url)
    return result


class ArkansasOpenOriginalEvidence(unittest.TestCase):
    def test_current_deployed_master_diff_is_limited_to_open_binding_and_preservation(self):
        prior = subprocess.check_output(['git', 'show', '76d190aff0b270f62964bce1bdcc99cc93c86752:registry_snapshot_server.py'], text=True, encoding='utf8')
        trees = [ast.parse(prior), ast.parse(Path(m.__file__).read_text(encoding='utf8'))]
        for tree in trees:
            tree.body = [n for n in tree.body if not (isinstance(n, ast.FunctionDef)
                and n.name in {'search_ar_precise', 'normalize_registry_match_fields'})]
        self.assertEqual(ast.dump(trees[0]), ast.dump(trees[1]))

    def test_three_original_source_rows_preserve_evidence_identity_without_filing_status(self):
        for source in SOURCES:
            with self.subTest(ein=source['ein']):
                result = original_result(source)
                self.assertTrue(preserves_identity(result))
                original_name = result.matched_registry_name
                m.normalize_registry_match_fields(result, m.checker.Organization(source['name'], source['ein']))
                self.assertEqual(result.matched_registry_name, original_name)
                self.assertEqual(result.status, 'Unable to Confirm')
                self.assertFalse(result.success)
                self.assertEqual(hashlib.sha256((FIXTURES/source['image']).read_bytes()).hexdigest(), source['image_sha256'])

    def test_prior_build_erases_reported_original_identity(self):
        prior = subprocess.check_output(['git', 'show', '76d190aff0b270f62964bce1bdcc99cc93c86752:registry_snapshot_server.py'], text=True, encoding='utf8')
        function = next(n for n in ast.parse(prior).body if isinstance(n, ast.FunctionDef) and n.name == 'normalize_registry_match_fields')
        namespace = dict(m.__dict__)
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<prior normalize>', 'exec'), namespace)
        source = SOURCES[0]
        result = original_result(source)
        namespace['normalize_registry_match_fields'](result, m.checker.Organization(source['name'], source['ein']))
        self.assertEqual(result.matched_registry_name, '')

    def test_mutated_or_unaccepted_identity_does_not_survive(self):
        original = original_result(SOURCES[0])
        for field, value in [('state', 'NV'), ('status_reason', ''), ('status', 'Current'),
                ('success', True), ('ein', '999999999'), ('matched_registry_name', 'Other charity'),
                ('matched_registry_identifier', 'invented'), ('source_url', 'https://example.org/'),
                ('raw_status_text', 'Current'), ('_cc_ar_open_query', 'Other'),
                ('_cc_ar_open_binding', None)]:
            result = copy.deepcopy(original)
            setattr(result, field, value)
            with self.subTest(field=field):
                self.assertFalse(preserves_identity(result))
        for field, value in [('_cc_identity', 'unconfirmed'), ('type', 'Paid Solicitor'), ('status', 'Current')]:
            result = copy.deepcopy(original)
            result._cc_ar_open_row[field] = value
            self.assertFalse(preserves_identity(result))


if __name__ == '__main__':
    unittest.main(verbosity=2)
