"""Three original ED records and supplemental identity/pixel guards; not a cohort gate."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import pa_selected_evidence as selected
from testing.test_post100_source_contracts import prior_function

FIXTURES = Path(__file__).parent / 'fixtures/post100-pa-denial-20261225'


class PennsylvaniaDenial(unittest.TestCase):
    def setUp(self):
        receipt = json.loads((FIXTURES / 'receipt.json').read_bytes())
        raw = (FIXTURES / 'original-hospital-response.json').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), receipt['sha256'])
        self.rows = [r for r in json.loads(raw)['Table'] if r.get('StatusCode') == 'ED']
        self.assertEqual(len({r['PersonId'] for r in self.rows}), 3)

    def test_two_additional_real_unissued_denials_keep_exact_ein_identity(self):
        cases = json.loads((FIXTURES / 'own-ein-unissued-cases.json').read_bytes())
        self.assertEqual(len({case['ein'] for case in cases}), 2)
        for case in cases:
            with self.subTest(ein=case['ein']):
                raw = (FIXTURES / case['file']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['sha256'])
                data = json.loads(raw)
                self.assertEqual(data['Table1'], [{'RESULTCOUNT': 1}])
                row = data['Table'][0]
                self.assertEqual(master.canonical_ein_digits(row['EIN']), case['ein'])
                self.assertTrue(master.pa_unissued_denied_exemption(row))
                org = master.checker.Organization(case['name'], case['ein'])
                with patch.object(master, 'known_names_for_ein', return_value=[]):
                    result = master.pa_completed_name_rows(org, [row], selected.URL)
                master.normalize_registry_match_fields(result, org)
                self.assertEqual(result.status, 'Unable to Confirm')
                self.assertFalse(result.success)
                self.assertEqual(result.matched_registry_name, case['name'])
                self.assertEqual(result.matched_registry_identifier, case['person_id'])
                self.assertTrue(selected.preserves_denied_identity(result))
                native = (FIXTURES / case['native_file']).read_bytes()
                self.assertEqual(hashlib.sha256(native).hexdigest(), case['native_sha256'])
                run = SimpleNamespace(state='PA', ein=case['ein'], pa_detail_hash=case['native_sha256'],
                    pa_detail_identity=(case['ein'], case['name'], case['person_id']))
                public = {**master.checker.asdict(result), 'reason_code': result.reason_code,
                    'computed_due_date': '', 'pa_source_status': {'schema': 1, 'code': row['StatusCode'],
                        'label': row['StatusName'], 'source_identifier': str(row['PersonId'])}}
                self.assertTrue(selected.image_bound(run, public, case['native_url'], native, case['native_kind']))
                self.assertFalse(selected.image_bound(run, {**public, 'ein': '123456789'},
                    case['native_url'], native, case['native_kind']))
                result.ein = '123456789'
                self.assertFalse(selected.preserves_denied_identity(result))

    def test_source_variants_do_not_infer_exemption_from_a_denial(self):
        old = prior_function('registry_snapshot_server.py', 'pa_completed_name_rows', vars(master))
        for row in self.rows:
            ein = master.canonical_ein_digits(row.get('EIN') or '') or '540506321'
            org = master.checker.Organization(row['EntityName'].strip(), ein)
            with self.subTest(identifier=row['PersonId']), patch.object(master, 'known_names_for_ein', return_value=[]):
                result = master.pa_completed_name_rows(org, [row], selected.URL)
                if not row.get('CertificateNumber'):
                    self.assertEqual(old(org, [row], selected.URL).status, 'Exempt')
                    self.assertEqual(result.status, 'Unable to Confirm')
                    self.assertFalse(result.success)
                    self.assertEqual(result.reason_code, 'PA_EXEMPTION_DENIED')
                    self.assertEqual(result.computed_due_date, '')
                    self.assertFalse(result._cc_identity_review['search_complete'])
                    self.assertTrue(selected.denied_lookup(result))
                else:
                    self.assertEqual(result.status, 'Delinquent')
                    self.assertFalse(selected.denied_lookup(result))
                self.assertNotEqual(result.status, 'Exempt')
                conflict = copy.deepcopy(row)
                conflict['EIN'] = '123456789'
                self.assertIsNone(master.pa_completed_name_rows(org, [conflict], selected.URL))

    def test_actual_original_grid_remains_bound_to_its_selected_identity(self):
        receipt = json.loads((FIXTURES / 'hospital-grid-receipt.json').read_bytes())
        raw = (FIXTURES / 'hospital-original-grid.png').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), receipt['sha256'])
        source = receipt['source_status']
        data = dict(state='PA', ein=receipt['ein'], success=False, status='Unable to Confirm',
                    reason_code='PA_EXEMPTION_DENIED', raw_status_text='Exemption Denied',
                    computed_due_date='', pa_source_status=source,
                    matched_registry_name=receipt['name'], matched_registry_identifier=source['source_identifier'])
        run = SimpleNamespace(state='PA', ein=receipt['ein'], pa_selected_images={
            receipt['sha256']: (receipt['ein'], receipt['name'], source['source_identifier'])})
        self.assertTrue(selected.image_bound(run, data, receipt['source_url'], raw, 'image'))
        for change in [dict(ein='123456789'), dict(matched_registry_identifier='1'),
                       dict(reason_code='OTHER'), dict(computed_due_date='2027-01-01')]:
            self.assertFalse(selected.image_bound(run, {**data, **change}, receipt['source_url'], raw, 'image'))
        self.assertFalse(selected.image_bound(run, data, receipt['source_url'], raw + b'x', 'image'))

    def test_signed_acceptance_preserves_unknown_status_and_original(self):
        receipt = json.loads((FIXTURES / 'hospital-grid-receipt.json').read_bytes())
        row = receipt['context']['records'][0]
        # This reference is an isolated signing test boundary. Native original
        # archiving is independently checked above and by the fresh full-master receipt.
        original = '/state-snapshots/' + receipt['sha256'] + '.pdf'
        context = copy.deepcopy(receipt['context'])
        context['records'][0]['evidence_url'] = original
        context['owner'] = ['local-qa@example.org', 'offline-device']
        data = dict(organization_name=receipt['name'], ein=receipt['ein'], state='PA',
                    status='Unable to Confirm', success=False, matched_registry_name='',
                    matched_registry_identifier='', comments='Exemption Denied; filing status unconfirmed.',
                    source_note='', source_url=receipt['source_url'], raw_status_text='Exemption Denied',
                    computed_due_date='', evidence_url='', reason_code='PA_EXEMPTION_DENIED')
        with patch.object(master, 'APP_VERSION', 'local-pa-denial-staging'), \
             patch.object(master, 'NY_CONNECTOR_SIGNING_KEY', 'local-test-only-signing-key-' * 3), \
             patch.object(master, 'log_event'), \
             patch.object(master, 'trial_identity', return_value=None):
            master.attach_identity_review(data, context)
            review = data['identity_review']
            payload = dict(token=review['token'], ein=data['ein'], state='PA',
                           candidate_id=review['candidates'][0]['id'])
            accepted = master.resolve_identity_review({**payload, 'action': 'accept'}, *context['owner'])
            self.assertEqual(accepted['status'], 'Unable to Confirm')
            self.assertFalse(accepted['success'])
            self.assertEqual(accepted['evidence_url'], original)
            rejected = master.resolve_identity_review({**payload, 'action': 'reject'}, *context['owner'])
            self.assertEqual(rejected['status'], 'Unable to Confirm')
            self.assertFalse(rejected['success'])
            cleared = master.resolve_identity_review({**payload, 'action': 'clear'}, *context['owner'])
            self.assertNotEqual(cleared['status'], 'Not Registered')


if __name__ == '__main__':
    unittest.main()
