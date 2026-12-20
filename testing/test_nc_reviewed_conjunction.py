"""Original NC alias regression plus supplemental identity safeguards.

Only one independently captured organization is represented. Punctuation
controls below are synthetic and never count toward the500-source gate.
"""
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


FIXTURE=Path(__file__).parent/'fixtures/nc-reviewed-conjunction-original-bundle-20261220'


class ReviewedConjunction(unittest.TestCase):
    def setUp(self):
        self.entered='Community Service Alliance'
        self.ein='000000001'
        self.alias="National Officers and Firefighters Children's Foundation"
        self.observed="National Officers & Firefighters Children's Foundation"
        self.context=master.REVIEWED_NAME_CONTEXT.set({self.ein:(self.alias,)})
        self.trial=patch.object(master,'trial_identity',return_value={'permanent_staging':True})
        self.trial.start()

    def tearDown(self):
        self.trial.stop()
        master.REVIEWED_NAME_CONTEXT.reset(self.context)

    def scores(self,name,ein='',state='NC'):
        return master.final_four_search_candidate_scores(self.entered,self.ein,state,{'name':name,'ein':ein})

    def test_complete_reviewed_ampersand_and_reverse_spelling_are_retained(self):
        self.assertTrue(any(s['reason']=='MATCH_REVIEWED_ALTERNATE_NAME'for s in self.scores(self.observed)))
        context=master.REVIEWED_NAME_CONTEXT.set({self.ein:(self.observed,)})
        try:self.assertTrue(any(s['reason']=='MATCH_REVIEWED_ALTERNATE_NAME'for s in self.scores(self.alias)))
        finally:master.REVIEWED_NAME_CONTEXT.reset(context)

    def test_mixed_conjunctions_and_backtick_keep_the_entire_reviewed_name(self):
        alias="Officers and Firefighters & Families Children's Foundation"
        context=master.REVIEWED_NAME_CONTEXT.set({self.ein:(alias,)})
        try:
            found=master.nc_identity_comparison_names(["Officers & Firefighters and Families Children`s Foundation"],self.entered,self.ein)
            self.assertIn(alias,found)
        finally:master.REVIEWED_NAME_CONTEXT.reset(context)

    def test_unknown_alias_added_affiliate_and_changed_word_order_stay_rejected(self):
        for name in [self.observed+' of Carolina',self.observed+' Action Fund',
                     "National Firefighters & Officers Children's Foundation",
                     "Officers & Firefighters Children's Foundation",'National Officers']:
            with self.subTest(name=name):self.assertTrue(all(s['decision']=='rejected'for s in self.scores(name)))
        context=master.REVIEWED_NAME_CONTEXT.set({})
        try:self.assertTrue(all(s['decision']=='rejected'for s in self.scores(self.observed)))
        finally:master.REVIEWED_NAME_CONTEXT.reset(context)

    def test_source_ein_conflict_still_rejects_the_punctuation_equivalent(self):
        self.assertTrue(all(s['reason']=='REJECT_DIFFERENT_EIN'for s in self.scores(self.observed,'000000002')))

    def test_comparison_does_not_change_other_states_or_source_fields(self):
        self.assertTrue(all(s['decision']=='rejected'for s in self.scores(self.observed,state='AL')))
        names=[self.observed];master.nc_identity_comparison_names(names,self.entered,self.ein)
        self.assertEqual(names,[self.observed])

    def test_original_source_fails_before_fix_and_passes_complete_candidate_path(self):
        scope=dict(vars(master))
        exec(compile((FIXTURE/'PRIOR-NC-COMPARISON.py').read_text(encoding='utf-8'),'prior-nc-comparison','exec'),scope)
        with tempfile.TemporaryDirectory()as folder,contextlib.redirect_stdout(io.StringIO()):
            old=Path(folder)/'prior';candidate=Path(folder)/'candidate'
            shutil.copytree(FIXTURE,old);shutil.copytree(FIXTURE,candidate)
            with patch.object(master,'nc_identity_comparison_names',scope['nc_apostrophe_comparison_names']):
                with self.assertRaises(AssertionError):run(old)
            prior=json.loads((old/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))
            self.assertEqual(prior['final_result']['status'],'Not Registered')
            self.assertFalse(any(q['operation']=='detail'for q in prior['queries']))
            self.assertTrue(run(candidate))
            result=json.loads((candidate/'LOCAL-REPLAY.json').read_text(encoding='utf-8'))
            self.assertEqual(result['final_result']['matched_registry_identifier'],'SL003062')
            self.assertEqual(result['final_result']['status'],'Delinquent')
            self.assertEqual(result['final_result']['renewal_date'],'2025-12-02')
            self.assertTrue(result['comments_evidence_link_checked'])
            self.assertTrue(result['identity_source_replays'])


if __name__=='__main__':unittest.main()
