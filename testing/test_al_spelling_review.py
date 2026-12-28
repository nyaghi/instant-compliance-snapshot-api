"""Original Alabama spelling failure plus supplemental safety controls.

Only the retained reported organization is source-backed in this module.
Mutations and synthetic names below are not qualified organizations.
"""
import copy
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m

CASE=json.loads((Path(__file__).parent/'fixtures/al-spelling-review-20261228/reported-source-case.json').read_text(encoding='utf-8'))

class AlabamaSpellingReview(unittest.TestCase):
    def setUp(self):
        self.org=m.checker.Organization(CASE['organization']['name'],CASE['organization']['ein'])
        token=m.REVIEWED_NAME_CONTEXT.set({self.org.ein:tuple(CASE['aliases'])})
        self.addCleanup(m.REVIEWED_NAME_CONTEXT.reset,token)
        p=patch.object(m,'trial_identity',return_value={'origin':'offline','permanent_staging':True})
        p.start();self.addCleanup(p.stop)
        self.original=next(e for e in CASE['evidence'] if e['query']['name']=='Jewish National Fund')

    def row(self):
        return m.final_four_search_evidence(copy.deepcopy(self.original),'AL',self.original['query'])[0]

    def test_actual_completed_source_retains_unaccepted_identity(self):
        sources={json.dumps(e['query'],sort_keys=True):e for e in CASE['evidence']}
        def source(query):
            return copy.deepcopy(sources[json.dumps(query,sort_keys=True)])
        with (patch.object(m,'identity_fetch',side_effect=OSError('offline')),
              patch.object(m,'identity_source_result',side_effect=OSError('offline'))):
            result=m.final_four_browser_lookup(self.org,'AL',source,time.monotonic()+90)
        self.assertFalse(result.success)
        self.assertEqual(result.status,'Needs Review')
        rows=result._cc_identity_review['records']
        self.assertEqual([(r['identifier'],r['_identity_outcome']) for r in rows],[('AL99-213','possible')])
        self.assertEqual(rows[0]['name'],self.original['rows'][0][0])
        self.assertEqual(rows[0]['expiration'].isoformat(),'2027-12-29')

    def test_original_candidate_survives_source_compaction_and_later_failure(self):
        record={'state':'AL','organization_name':self.org.organization_name,'ein':self.org.ein,
                'mode':'standard','alternate_names':CASE['aliases'],'completed':[]}
        compact=m.final_four_compact_search_evidence(record,copy.deepcopy(self.original))
        self.assertEqual(compact['total'],1)
        record['completed']=[{'query':self.original['query'],'evidence':copy.deepcopy(self.original)}]
        retained=m.al_completed_candidates_for_review(record)
        self.assertEqual([(r['identifier'],r['_identity_outcome']) for r in retained],[('AL99-213','possible')])

    def test_geographic_conflict_does_not_turn_close_full_name_into_absence(self):
        row=self.row()
        scores=m.final_four_search_candidate_scores(self.org.organization_name,self.org.ein,'AL',row)
        self.assertTrue(any(s['decision']=='possible' for s in scores))
        self.assertFalse(m.weak_candidate_in_different_region(self.org,row,scores,'CA'))
        self.assertEqual(m.licensed_charity_identity(self.org,row,'AL',time.monotonic()+2),'possible')

    def test_different_ein_and_prior_rejection_are_preserved(self):
        row=self.row();row['ein']='123456789'
        self.assertEqual(m.licensed_charity_identity(self.org,row,'AL',time.monotonic()+2),'rejected')
        token=m.USER_IDENTITY_CONTEXT.set({'state':'AL','ein':self.org.ein,'rejected':['AL99-213']})
        try:self.assertEqual(m.licensed_charity_identity(self.org,self.row(),'AL',time.monotonic()+2),'rejected')
        finally:m.USER_IDENTITY_CONTEXT.reset(token)

    def test_spelling_control_does_not_admit_reordered_affiliate_or_short_names(self):
        for target,source in [('Cedar Green Research','Green Cedar Research'),
            ('Cedar Green Research','Cedar Green Research Florida'),
            ('Cedar Green Research','Cedar Greer Research Foundation'),
            ('Cedar Fund Research','Cedar Fend Research'),
            ('Cedar Green Research','Cedar Greer Reseorch')]:
            with self.subTest(source=source):
                self.assertFalse(m.single_token_typo_review_candidate(target,source,minimum_word_length=5))

    def test_other_states_and_nontrial_alabama_keep_existing_rules(self):
        row=self.row()
        with patch.object(m,'trial_identity',return_value=None):
            scores=m.final_four_search_candidate_scores(self.org.organization_name,self.org.ein,'AL',row)
            self.assertTrue(all(s['decision']=='rejected' for s in scores))
        for state in ['DC','TN','NV']:
            scores=m.final_four_search_candidate_scores(self.org.organization_name,self.org.ein,state,self.row())
            self.assertFalse(any(s['reason']=='MATCH_SINGLE_TOKEN_TYPO_REVIEW' for s in scores))
        self.assertFalse(m.single_token_typo_review_candidate('Cedar Green Research','Cedar Greer Research'))

    def test_second_independently_captured_false_negative_reaches_signed_review(self):
        cases=json.loads((Path(__file__).parent/'fixtures/al-spelling-review-20261228/additional-source-cases.json').read_text(encoding='utf-8'))
        case=next(c for c in cases if c['organization']['ein']=='133408731')
        org=m.checker.Organization(case['organization']['name'],case['organization']['ein'])
        token=m.REVIEWED_NAME_CONTEXT.set({org.ein:tuple(case['aliases'])})
        sources={json.dumps(e['query'],sort_keys=True):e for e in case['evidence']}
        try:
            with (patch.object(m,'identity_fetch',side_effect=OSError('offline')),
                  patch.object(m,'identity_source_result',side_effect=OSError('offline'))):
                result=m.final_four_browser_lookup(org,'AL',lambda q:copy.deepcopy(sources[json.dumps(q,sort_keys=True)]),time.monotonic()+90)
            self.assertFalse(result.success)
            self.assertEqual(result.status,'Needs Review')
            rows=result._cc_identity_review['records']
            self.assertEqual([(r['identifier'],r['_identity_outcome'])for r in rows],[('AL07-299','possible')])
            self.assertEqual(rows[0]['name'],'Network for Teaching Enterepreneurship')
            self.assertEqual(rows[0]['expiration'].isoformat(),'2027-03-28')
        finally:m.REVIEWED_NAME_CONTEXT.reset(token)

if __name__=='__main__':unittest.main()
