"""Actual abbreviated Alabama registration, with supplemental identity-conflict guards."""
import copy, hashlib, json, time, unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m

ROOT = Path(__file__).parent / 'fixtures/al-abbreviated-history-20261228'


class AbbreviatedHistory(unittest.TestCase):
    def setUp(self):
        self.proof = json.loads((ROOT / 'provenance.json').read_bytes())
        self.source = json.loads((ROOT / 'original-records.json').read_bytes())
        self.org = m.checker.Organization(self.proof['organization']['name'], self.proof['organization']['ein'])
        self.rows = m.al_charity_search_evidence(self.source)

    def test_original_newer_row_is_possible_never_automatically_accepted(self):
        self.assertEqual(hashlib.sha256((ROOT / 'original.jpg').read_bytes()).hexdigest(), self.proof['native_sha256'])
        old, newer = self.rows
        self.assertLess(old['source_issued'], newer['source_issued'])
        self.assertEqual(newer['expiration'].isoformat(), '2027-03-31')
        with patch.object(m, 'trial_identity', return_value={'permanent_staging': True}), patch.object(m, 'known_names_for_ein', side_effect=lambda ein: self.proof['reviewed_names'] if m.canonical_ein_digits(ein) == self.org.ein else []):
            scores = m.final_four_search_candidate_scores(self.org.organization_name, self.org.ein, 'AL', newer)
            self.assertTrue(any(s['reason'] == 'AL_REGISTRY_ABBREVIATION_REVIEW' and s['decision'] == 'possible' for s in scores))
            self.assertEqual(m.licensed_charity_identity(self.org, newer, 'AL', time.monotonic() + 10), 'possible')

    def test_newer_unconfirmed_record_prevents_older_closed_conclusion(self):
        def identity(org, row, state, deadline):
            if row['identifier'] == 'AL05-381':
                return 'accepted'
            row['match'] = {'reason': 'AL_REGISTRY_ABBREVIATION_REVIEW'}
            return 'possible'
        with patch.object(m, 'licensed_charity_identity', side_effect=identity):
            selected, reason = m.select_licensed_charity(self.org, self.rows, 'AL', time.monotonic() + 10)
        self.assertIsNone(selected)
        self.assertIn('newer open registration', reason)
        self.assertTrue(m.al_newer_abbreviated_registration(self.rows))

    def test_conflicting_ein_wrong_order_extra_scope_and_other_states_are_not_promoted(self):
        # These are altered adversarial inputs, not independently evidenced organizations.
        newer = self.rows[1]
        with patch.object(m, 'trial_identity', return_value={'permanent_staging': True}), patch.object(m, 'known_names_for_ein', side_effect=lambda ein: self.proof['reviewed_names'] if m.canonical_ein_digits(ein) == self.org.ein else []):
            different = {**newer, 'ein': '000000000'}
            self.assertTrue(all(s['decision'] == 'rejected' for s in m.final_four_search_candidate_scores(self.org.organization_name, self.org.ein, 'AL', different)))
            self.assertEqual(m.licensed_charity_identity(self.org, different, 'AL', time.monotonic() + 10), 'rejected')
            self.assertFalse(any(s.get('reason') == 'AL_REGISTRY_ABBREVIATION_REVIEW' for s in m.final_four_search_candidate_scores(self.org.organization_name, self.org.ein, 'TN', copy.deepcopy(newer))))
        for changed in ['Museum Ntl Sept 11 Memorial at the WTC', newer['name'] + ' Regional Foundation']:
            self.assertFalse(any(m.abbreviated_ordered_name_review_candidate(target, changed) for target in [self.org.organization_name, *self.proof['reviewed_names']]))

    def test_two_additional_distinct_original_abbreviated_labels(self):
        proof = json.loads((ROOT / 'additional-provenance.json').read_bytes())
        self.assertEqual(hashlib.sha256((ROOT / 'additional-original.png').read_bytes()).hexdigest(), proof['original_native_sha256'])
        source = json.loads((ROOT / 'additional-original-records.json').read_bytes())
        self.assertTrue(source['complete'])
        self.assertEqual(len(source['rows']), 14)
        self.assertEqual(len({c['ein'] for c in proof['cases']}), 2)
        for case in proof['cases']:
            row = next(row for row in source['rows'] if row[1] == case['identifier'])
            self.assertEqual(row[0], case['source_name'])
            self.assertEqual(row[2], case['source_status'])
            if case['expected_automatic_identity'] == 'possible':
                self.assertTrue(m.abbreviated_ordered_name_review_candidate(case['name'], row[0]))
            else:
                # An already abbreviated legal name is an exact-name control,
                # not a fabricated expanded alias or another positive change.
                self.assertEqual(m.complete_name_identity_key(case['name']), m.complete_name_identity_key(row[0]))


if __name__ == '__main__':
    unittest.main()
