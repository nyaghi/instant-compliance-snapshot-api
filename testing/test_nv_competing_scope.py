"""Original ORION source: an unsupported related institution is not the foundation."""
import copy
import json
import socket
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as cc

SOURCE = json.loads((Path(__file__).parent/'fixtures/nv-competing-scope-20261227/source.json').read_text(encoding='utf-8'))


class NevadaCompetingScope(unittest.TestCase):
    def run_source(self, packets=None):
        packets = copy.deepcopy(packets or SOURCE['packets'])
        org = SOURCE['organization']
        observed = []
        def source(query):
            original = next((p for p in packets if p['query'] == query), None)
            self.assertIsNotNone(original, ('Uncaptured source query', query))
            observed.append(query)
            return copy.deepcopy(original)
        token = cc.REVIEWED_NAME_CONTEXT.set({org['ein']: tuple(SOURCE['reviewed_alternate_names'])})
        try:
            with patch.object(cc, 'trial_identity', return_value=True), patch.object(socket.socket, 'connect', side_effect=OSError('Offline original-source regression')):
                result = cc.final_four_browser_lookup(cc.checker.Organization(org['name'], org['ein']), 'NV', source)
        finally:
            cc.REVIEWED_NAME_CONTEXT.reset(token)
        return result, observed

    def test_original_confirmed_withdrawn_foundation_survives_partial_business_record(self):
        result, observed = self.run_source()
        self.assertEqual(result.status, 'Closed / Withdrawn / Canceled')
        self.assertTrue(result.success)
        self.assertEqual(result.matched_registry_identifier, 'NV20191502534')
        self.assertEqual(result.raw_status_text, 'Withdrawn')
        self.assertEqual(len([q for q in observed if q['operation'] == 'search']), 2)
        self.assertTrue(any(r['identifier'] == 'NV20260021342' for r in result.rejected_candidates))

    def test_supplemental_without_confirmed_primary_scope_stays_unconfirmed(self):
        packets = copy.deepcopy(SOURCE['packets'])
        primary = 'NV20191502534'
        for packet in packets:
            if packet['query']['operation'] == 'search':
                packet['rows'] = [r for r in packet['rows'] if r['identifier'] != primary]
                packet['total'] = len(packet['rows'])
        result, _ = self.run_source(packets)
        self.assertEqual(result.status, 'Unable to Confirm')
        self.assertFalse(result.success)

    def test_supplemental_conflicting_primary_ein_cannot_be_published(self):
        packets = copy.deepcopy(SOURCE['packets'])
        packets[1]['fields']['FEIN'] = '99-9999999'
        result, _ = self.run_source(packets)
        self.assertFalse(result.success)
        self.assertEqual(result.status, 'Unable to Confirm')
        self.assertFalse(getattr(result, 'matched_registry_identifier', ''))

    def test_supplemental_same_ein_business_scope_is_not_discarded(self):
        packets = copy.deepcopy(SOURCE['packets'])
        packets[3]['fields']['FEIN'] = SOURCE['organization']['ein']
        result, _ = self.run_source(packets)
        self.assertFalse(result.success)
        self.assertEqual(result.status, 'Unable to Confirm')

    def test_supplemental_exact_source_alias_keeps_scope_hold(self):
        packets = copy.deepcopy(SOURCE['packets'])
        packets[3]['fields']['IRS Registered Name'] = SOURCE['organization']['name']
        result, _ = self.run_source(packets)
        self.assertFalse(result.success)
        self.assertEqual(result.status, 'Unable to Confirm')

    def test_supplemental_reviewed_alias_identity_does_not_classify_business_scope(self):
        org = SOURCE['organization']
        detail = SOURCE['packets'][3]
        row = cc.nv_scope_identity_record(SOURCE['packets'][2]['rows'][0], detail, detail['query'], org['ein'])
        context = cc.REVIEWED_NAME_CONTEXT.set({org['ein']: tuple(SOURCE['reviewed_alternate_names'] + [row['name']])})
        try:
            with patch.object(cc, 'trial_identity', return_value=True), patch.object(socket.socket, 'connect', side_effect=OSError('Offline supplemental control')):
                outcome = cc.licensed_charity_identity(cc.checker.Organization(org['name'], org['ein']), row, 'NV', time.monotonic()+1)
        finally:
            cc.REVIEWED_NAME_CONTEXT.reset(context)
        self.assertEqual(outcome, 'accepted')  # Existing reviewed-name identity contract.
        self.assertEqual(row['status'], 'Unable to Confirm')

    def test_supplemental_binding_failures_never_admit_scope_identity(self):
        detail = SOURCE['packets'][3]
        row = SOURCE['packets'][2]['rows'][0]
        query = detail['query']
        for mutation in ('identifier', 'name', 'type', 'ein', 'url', 'incomplete', 'query'):
            changed = copy.deepcopy(detail)
            if mutation == 'identifier': changed['fields']['NV Business ID'] = 'NV00000000000'
            elif mutation == 'name': changed['fields']['Entity Name'] = 'Other entity'
            elif mutation == 'type': changed['fields']['Entity Type'] = 'Domestic Corporation (78)'
            elif mutation == 'ein': changed['fields']['FEIN'] = '99-9999999'
            elif mutation == 'url': changed['source_url'] = 'https://example.org/record'
            elif mutation == 'query': changed['query'] = {**query, 'identifier': 'NV00000000000'}
            else: changed['complete'] = False
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                cc.nv_scope_identity_record(row, changed, query, SOURCE['organization']['ein'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
