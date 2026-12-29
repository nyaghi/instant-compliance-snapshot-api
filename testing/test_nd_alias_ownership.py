"""The original main50 alias collision; one real organization, not eight cases."""
import hashlib
import copy
import json
import os
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import nd_browser

FIXTURE = Path(__file__).parent / 'fixtures/nd-alias-office-20261229'


class SourceMissing(BaseException):
    pass


class AliasOwnership(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((FIXTURE / 'reported-source.json').read_text())
        self.start = self.case['organization']
        self.org = master.checker.Organization(self.start['organization_name'], self.start['ein'])
        self.receipts = {json.dumps(row['query'], sort_keys=True): row for row in self.case['source_receipts']}
        reviewed = master.REVIEWED_NAME_CONTEXT.set({self.start['ein']: self.start['alternate_names']})
        mode = master.LAB_LOOKUP_MODE_CONTEXT.set('standard')
        self.addCleanup(master.REVIEWED_NAME_CONTEXT.reset, reviewed)
        self.addCleanup(master.LAB_LOOKUP_MODE_CONTEXT.reset, mode)
        app = patch.object(master, 'APP_VERSION', '2026.09.29.2-performance-lab')
        app.start()
        self.addCleanup(app.stop)

    def collect(self, query):
        key = json.dumps(query, sort_keys=True)
        if key not in self.receipts:
            raise SourceMissing('An additional real response is required: ' + key)
        return nd_browser.clean(self.receipts[key], query)

    def lookup(self):
        with patch.object(master, 'identity_fetch', side_effect=AssertionError('Offline source replay only')):
            return master.search_nd_completed(None, self.org, browser_evidence=self.collect)

    def test_original_source_establishes_the_demonstrated_collision(self):
        image = self.case['native_original']
        self.assertEqual(hashlib.sha256((FIXTURE / image['file']).read_bytes()).hexdigest(), image['sha256'])
        foreign = self.case['foreign_identity']['fields']
        self.assertNotEqual(str(foreign['ein']), self.start['ein'])
        detail = next(row for row in self.case['source_receipts'] if row['query']['operation'] == 'detail')
        self.assertEqual(detail['name'], foreign['name'])
        self.assertEqual(master.registry_street_key(detail['fields']['Principal Address'].splitlines()[0]),
                         master.registry_street_key(foreign['address']))
        self.assertTrue(self.case['prior_build']['result']['success'])
        self.assertEqual(self.case['prior_build']['result']['public_status'], 'Closed / Withdrawn / Canceled')

    def test_alias_without_primary_identity_cannot_apply_the_foreign_standing(self):
        result = self.lookup()
        self.assertFalse(result.success)
        self.assertEqual(result.status, 'Needs Review')  # Internal; public route supplies signed Confirm match.
        review = result._cc_identity_review
        self.assertTrue(review['search_complete'])
        self.assertEqual(len(review['records']), 1)
        candidate = review['records'][0]
        self.assertEqual(candidate['name'], 'Pelotonia')
        self.assertEqual(candidate['identifier'], '0005743401')
        self.assertEqual(candidate['status'], 'Closed / Withdrawn / Canceled')
        self.assertEqual(candidate['_identity_outcome'], 'possible')

    def test_signed_choices_preserve_conditional_source_status_and_completed_rejection(self):
        result = self.lookup()
        context = result._cc_identity_review
        base = dict(organization_name=self.start['organization_name'], ein='31-1145986',
                    state='ND', status='Unable to Confirm', success=False,
                    comments=result.source_note, source_note=result.source_note,
                    source_url=nd_browser.SOURCE, reviewed_alternate_names=self.start['alternate_names'])
        with patch.object(master, 'trial_identity', return_value={'origin': 'https://staging.example.test'}), \
             patch.object(master, 'NY_CONNECTOR_SIGNING_KEY', 'test-only-nd-identity-key-' * 2), \
             patch.dict(os.environ, {'CE_AURORA_STAGING_BRIDGE': '0'}):
            master.attach_identity_review(base, context)
            view = base['identity_review']
            self.assertEqual(len(view['candidates']), 1)
            self.assertEqual(base['status'], 'Unable to Confirm')
            candidate = view['candidates'][0]
            request = dict(token=view['token'], ein=base['ein'], state='ND', candidate_id=candidate['id'])
            accepted = master.resolve_identity_review({**request, 'action': 'accept'}, 'qa@example.invalid', 'local-only')
            self.assertEqual(accepted['status'], 'Closed / Withdrawn / Canceled')
            self.assertNotEqual(accepted['status'], 'Current')
            rejected = master.resolve_identity_review({**request, 'action': 'reject'}, 'qa@example.invalid', 'local-only')
            self.assertEqual(rejected['status'], 'Not Registered')


class RealAliasVariants(unittest.TestCase):
    def test_three_real_single_distinctive_token_alias_records_survive_review_filter(self):
        # Full organization replays above also cover a later primary record
        # superseding Parkinson's old alias; this checks that real old record
        # independently at the shared review boundary without changing a response.
        cases = json.loads((FIXTURE / 'alias-cases.json').read_text())['cases']
        for ein in ['841362696', '131866796', '311145986']:
            case = next(c for c in cases if c['organization']['ein'] == ein)
            start = case['organization']
            detail = next(e for e in case['original_receipts'] if e['query']['operation'] == 'detail')
            self.assertEqual(len(master.distinctive_match_tokens(detail['name'])), 1)
            token = master.REVIEWED_NAME_CONTEXT.set({ein: start['alternate_names']})
            try:
                org = master.checker.Organization(start['organization_name'], ein)
                row = dict(name=detail['name'], identifier=detail['identifier'],
                           raw_status=detail['fields']['Status'],
                           location=detail['fields'].get('Principal Address', ''))
                result = master.scope_identity_review_result(org, 'ND', [row], True,
                    nd_browser.SOURCE, retained_alias_scope=True)
                self.assertFalse(result.success)
                self.assertEqual(result._cc_identity_review['records'], [row])
            finally:
                master.REVIEWED_NAME_CONTEXT.reset(token)

    def test_real_alias_variants_keep_primary_and_alias_identity_separate(self):
        cases = json.loads((FIXTURE / 'alias-cases.json').read_text())['cases']
        self.assertEqual(len({c['organization']['ein'] for c in cases}), 8)
        for case in cases:
            start = case['organization']
            receipts = {json.dumps(e['query'], sort_keys=True): e for e in case['candidate_receipts']}
            def collect(query):
                key = json.dumps(query, sort_keys=True)
                if key not in receipts:
                    raise SourceMissing('Missing actual source response: ' + key)
                return nd_browser.clean(receipts[key], query)
            names = master.REVIEWED_NAME_CONTEXT.set({start['ein']: start['alternate_names']})
            mode = master.LAB_LOOKUP_MODE_CONTEXT.set('standard')
            try:
                with self.subTest(ein=start['ein']), \
                     patch.object(master, 'APP_VERSION', '2026.09.29.2-performance-lab'), \
                     patch.dict(master.IDENTITY_SOURCE_CACHE, {}, clear=True), \
                     patch.object(master, 'identity_fetch', side_effect=AssertionError('Offline source replay')):
                    org = master.checker.Organization(start['organization_name'], start['ein'])
                    result = master.search_nd_completed(None, org, browser_evidence=collect)
                    if start['ein'] == '131866796':
                        self.assertTrue(result.success)
                        self.assertEqual(result.matched_registry_identifier, '0004010133')
                        self.assertEqual(result.status, 'Active')
                        self.assertNotEqual(result.matched_registry_identifier,
                                            case['prior_build_result']['identifier'])
                    else:
                        self.assertFalse(result.success)
                        review = result._cc_identity_review
                        self.assertTrue(review['search_complete'])
                        self.assertTrue(1 <= len(review['records']) <= 3)
                        self.assertTrue(all(r['_identity_outcome'] == 'possible' for r in review['records']))
                        if start['ein'] == '520742294':
                            self.assertEqual(case['prior_build_result']['public_status'], 'Not Registered')
                            self.assertEqual(review['records'][0]['identifier'], '0003002079')
            finally:
                master.LAB_LOOKUP_MODE_CONTEXT.reset(mode)
                master.REVIEWED_NAME_CONTEXT.reset(names)

    def test_current_primary_metadata_requires_own_ein_verified_unexpired_evidence(self):
        # Real source bodies count as supporting captures, not additional ND organizations.
        index = json.loads((FIXTURE / 'identity-source-index.json').read_text())
        for entry in index:
            raw = (FIXTURE / entry['file']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), entry['sha256'])
            ein = entry['verified_ein']
            org = master.checker.Organization('A local transport input', ein)
            with self.subTest(ein=ein), patch.object(master, 'identity_fetch', return_value=raw), \
                 patch.dict(master.IDENTITY_SOURCE_CACHE, {}, clear=True):
                parsed = master.identity_irs_names(ein, time.monotonic() + 2, metadata_only=True)
                item = parsed['names'][0]
                key = master.identity_source_cache_key('IRS', ein)
                master.IDENTITY_SOURCE_CACHE[key] = (time.time() + 60, parsed)
                grouped = bool(parsed.get('group_identity'))
                self.assertEqual(master.nd_verified_primary_name(org, item['name']), not grouped)
                for field, value in [('verified', False), ('historical', True),
                                     ('identity_conflict', {'reason': 'Supplemental adverse control'})]:
                    altered = copy.deepcopy(parsed)
                    altered['names'][0][field] = value
                    master.IDENTITY_SOURCE_CACHE[key] = (time.time() + 60, altered)
                    self.assertFalse(master.nd_verified_primary_name(org, item['name']))
                master.IDENTITY_SOURCE_CACHE[key] = (time.time() - 1, parsed)
                self.assertFalse(master.nd_verified_primary_name(org, item['name']))
                altered = copy.deepcopy(parsed)
                altered['address']['ein'] = '000000001'
                master.IDENTITY_SOURCE_CACHE[key] = (time.time() + 60, altered)
                self.assertFalse(master.nd_verified_primary_name(org, item['name']))


if __name__ == '__main__':
    unittest.main()
