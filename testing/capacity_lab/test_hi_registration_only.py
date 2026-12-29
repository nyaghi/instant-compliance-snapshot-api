"""Registration document labels cannot establish a Hawaii annual filing year."""
from pathlib import Path
import json,time,unittest
from types import SimpleNamespace
from unittest.mock import patch
import registry_snapshot_server as c

ROOT=Path(__file__).resolve().parents[1]/'fixtures/hi-registration-only'
CASES=json.loads((ROOT/'PROVENANCE.json').read_text())

class HawaiiRegistrationOnlyTests(unittest.TestCase):
    def test_real_registration_only_sources_keep_verified_status_without_deadline(self):
        for case in CASES:
            with self.subTest(ein=case['ein']):
                org=c.checker.Organization(case['name'],case['ein'])
                source=(ROOT/(case['ein']+'.html')).read_text(encoding='utf8')
                self.assertEqual(len(case['registration_labels']),1)
                self.assertIn(case['registration_labels'][0],source)
                with patch.object(c,'trial_identity',return_value={'permanent_staging':True}), \
                     patch.object(c,'identity_fetch',side_effect=AssertionError('No annual-return anchor')), \
                     patch.object(c,'fiscal_year_end_for_ein',side_effect=AssertionError('No filing year established')):
                    result,body=c.hi_direct_details_from_source(org,source,case['source_url'])
                    self.assertEqual(getattr(result,'status_reason',''),'HI_EXACT_EIN_SOURCE_STATUS')
                    data=c.response_data_for_lookup(result,body,org,org.organization_name,org.ein,'HI',time.perf_counter())
                self.assertEqual(data['status'],'Current')
                self.assertFalse(data.get('computed_due_date'))
                self.assertFalse(data.get('tax_period_evidence'))
                self.assertIn('no filing deadline has been inferred',data.get('source_note',''))
                self.assertEqual(c.canonical_ein_digits(data['matched_registry_identifier']),case['ein'])

    def test_no_label_is_explicitly_unconfirmed_and_source_bound(self):
        for case in CASES:
            source=(ROOT/(case['ein']+'.html')).read_text(encoding='utf8')
            proof=c.hi_public_filing_period(SimpleNamespace(content=lambda:source,url=case['source_url']),case['ein'])
            self.assertTrue(proof.get('period_unconfirmed'))
            self.assertEqual(proof.get('ein'),case['ein'])
            self.assertEqual(proof.get('state_source_url'),case['source_url'])
            self.assertNotIn('tax_year_label',proof)

if __name__=='__main__':unittest.main()
