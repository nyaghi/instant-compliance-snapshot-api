"""Original clipped names and duplicate registration history; mutations are supplemental."""
import copy, hashlib, json, unittest
from pathlib import Path
from unittest.mock import patch
from bs4 import BeautifulSoup
import registry_snapshot_server as m

FIXTURES = Path(__file__).parent / 'fixtures/ar-reviewed-truncation-20261228'


class SelectedTruncation(unittest.TestCase):
    def cases(self):
        cases = json.loads((FIXTURES / 'receipts.json').read_bytes())
        self.assertEqual(len({c['ein'] for c in cases}), 3)
        for case in cases:
            for field in ['html', 'native']:
                self.assertEqual(hashlib.sha256((FIXTURES / case[field]).read_bytes()).hexdigest(), case[field + '_sha256'])
            rows = []
            for tr in BeautifulSoup((FIXTURES / case['html']).read_bytes(), 'html.parser').select('tbody tr'):
                cells = [td.get_text(' ', strip=True) for td in tr.select('td')]
                if len(cells) >= 4:
                    rows.append(dict(zip(['name', 'type', 'status', 'registration_date'], cells)))
            self.assertEqual(rows, case['rows'])
            yield case, rows

    def test_three_original_clipped_formats_preserve_exact_aliases_and_require_other_identity_choices(self):
        for case, rows in self.cases():
            org = m.checker.Organization(case['name'], case['ein'])
            with patch.object(m, 'known_names_for_ein', return_value=case['aliases']):
                selected = next(r for r in rows if any(m.ar_truncated_legal_name(r['name'], n) for n in [case['name'], *case['aliases']]))
                cards = m.ar_selected_truncated_candidates(org, rows, selected, case['source_url'])
                if any(m.complete_name_identity_key(selected['name']) == m.complete_name_identity_key(n) for n in [case['name'], *case['aliases']]):
                    # The observed boundary can also coincide with a complete
                    # reviewed legal alias. Preserve that existing exact path.
                    self.assertEqual(cards, [])
                    continue
                self.assertTrue(cards)
                self.assertTrue(all(c['_identity_outcome'] == 'possible' and not c['ein'] for c in cards))
                if case['ein'] == '611745872':
                    self.assertEqual(len(cards), 1)
                    self.assertEqual(cards[0]['initial'], '2020-01-09')
                    self.assertEqual(cards[0]['raw_status'], 'Current')
                    self.assertEqual(m.ar_selected_truncated_candidates(org, list(reversed(rows)), selected, case['source_url']), cards)

    def test_conflicting_or_undated_histories_cannot_supply_standing(self):
        case, rows = next((c, r) for c, r in self.cases() if c['ein'] == '611745872')
        org = m.checker.Organization(case['name'], case['ein'])
        # Altered rows test adverse guards only; they are not new source evidence.
        for field, value in [('registration_date', ''), ('registration_date', '2020-01-09')]:
            changed = copy.deepcopy(rows); changed[1][field] = value
            with patch.object(m, 'known_names_for_ein', return_value=case['aliases']):
                self.assertEqual(m.ar_selected_truncated_candidates(org, changed, changed[0], case['source_url'])[0]['status'], 'Unable to Confirm')

    def test_exact_names_ein_records_other_types_and_unrelated_names_do_not_enter_guard(self):
        case, rows = next((c, r) for c, r in self.cases() if c['ein'] == '611745872')
        org = m.checker.Organization(case['name'], case['ein'])
        with patch.object(m, 'known_names_for_ein', return_value=case['aliases']):
            for change in [{'name': case['name']}, {'ein': case['ein']}, {'ein': '000000000'}, {'type': 'Paid Solicitor'}, {'name': 'An unrelated organization'}]:
                selected = {**rows[0], **change}
                self.assertEqual(m.ar_selected_truncated_candidates(org, [selected], selected, case['source_url']), [])

    def test_incomplete_pagination_does_not_supply_standing_after_identity_review(self):
        case, rows = next((c, r) for c, r in self.cases() if c['ein'] == '611745872')
        org = m.checker.Organization(case['name'], case['ein'])
        # Supplemental completion flag control; original source rows unchanged.
        with patch.object(m, 'known_names_for_ein', return_value=case['aliases']):
            cards = m.ar_selected_truncated_candidates(org, rows, rows[0], case['source_url'], source_complete=False)
        self.assertEqual(cards[0]['status'], 'Unable to Confirm')
        self.assertEqual(cards[0]['raw_status'], 'Current')
        data = dict(organization_name=case['name'], ein=case['ein'], state='AR',
                    status='Unable to Confirm', success=False, computed_due_date='',
                    source_url=case['source_url'], comments='Original source pagination remains incomplete.')
        with patch.object(m, 'APP_VERSION', '2026.09.29.2-incomplete-source-test-staging'), \
                patch.object(m, 'NY_CONNECTOR_SIGNING_KEY', 'local-only-incomplete-source-key-' * 3), \
                patch.object(m, 'trial_identity', return_value=None), patch.object(m, 'log_event'):
            m.attach_identity_review(data, dict(records=cards, search_complete=False, freshness=''))
            review = data['identity_review']
            accepted = m.resolve_identity_review(dict(state='AR', ein=case['ein'], token=review['token'],
                candidate_id=review['candidates'][0]['id'], action='accept'), '', '')
        self.assertEqual(accepted['status'], 'Unable to Confirm')
        self.assertFalse(accepted['success'])
        self.assertEqual(accepted['raw_status_text'], 'Current')


if __name__ == '__main__':
    unittest.main()
