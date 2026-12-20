"""One real source failure; other priority controls are synthetic, count zero."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from testing.replay_nc_source_bundle import run

FIXTURE=Path(__file__).parent/'fixtures/nc-issued-before-broken-application-20261220'


class IssuedPriority(unittest.TestCase):
    def test_original_broken_application_cannot_erase_available_issued_evidence(self):
        scope=dict(vars(master))
        exec(compile((FIXTURE/'PRIOR-NC-RETRIEVAL-PRIORITY.py').read_text(encoding='utf-8'),'prior-nc-priority','exec'),scope)
        with tempfile.TemporaryDirectory()as folder,contextlib.redirect_stdout(io.StringIO()):
            old=Path(folder)/'prior';candidate=Path(folder)/'candidate'
            shutil.copytree(FIXTURE,old);shutil.copytree(FIXTURE,candidate)
            with patch.object(master,'prioritized_registry_candidates',scope['prioritized_registry_candidates']):
                with self.assertRaises(AssertionError):run(old)
            prior=json.loads((old/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))
            self.assertEqual(prior['final_result']['status'],'Unable to Confirm')
            self.assertFalse(any(q.get('identifier')=='SL014190'for q in prior['queries']))
            self.assertTrue(run(candidate))
            current=json.loads((candidate/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))
            self.assertEqual(current['first_result']['status'],'Unable to Confirm')
            self.assertFalse(current['first_result']['identity_review']['search_complete'])
            self.assertEqual(current['final_result']['matched_registry_identifier'],'SL014190')
            self.assertEqual(current['final_result']['renewal_date'],'2025-07-15')
            self.assertIn('not all north carolina results could be verified',current['final_result']['comments'].lower())
            self.assertTrue(current['native_match_control_exercised'])
            self.assertTrue(current['comments_evidence_link_checked'])
            self.assertTrue(any(q.get('identifier')=='NCAPP-17906865'for q in current['queries']))
            self.assertIn('NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR',
                          [step['error']for step in current['worker_replay']['steps']])

    def test_priority_preserves_all_records_confidence_and_other_states(self):
        name='Community Education Fund';ein='000000001'
        pending={'name':name,'identifier':'NCAPP-123','ein':''}
        issued={'name':name,'identifier':'SL123','ein':''}
        weak={'name':'Community Education Fund of Oregon','identifier':'SL456','ein':''}
        rows=[pending,weak,issued]
        with patch.object(master,'trial_identity',return_value={'permanent_staging':True}):
            found=master.prioritized_registry_candidates(name,ein,'NC',rows)
            self.assertEqual(found[0],issued)
            self.assertCountEqual(found,rows)
            self.assertEqual(rows,[pending,weak,issued])
            self.assertEqual(master.prioritized_registry_candidates(name,ein,'AL',[pending,issued]),[pending,issued])
            self.assertEqual(master.prioritized_registry_candidates(name,ein,'NC',[weak,pending])[0],pending)


if __name__=='__main__':unittest.main()
