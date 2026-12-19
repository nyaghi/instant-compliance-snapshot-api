"""Completed source searches, unrelated institutions and strict detail conflicts."""
import copy,json,os,time,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import dc_boss_discovery as d
from testing import test_dc_boss_discovery as f

class UniversityAdmission(unittest.TestCase):
    def setUp(self):f.BossDiscovery.setUp(self)

    def test_saved_failure_excludes_wrong_institutions_but_preserves_every_query_row(self):
        root=Path(os.environ['CC_THREE_ISSUES_SOURCE'])
        obs=json.loads((root/'dc-detail-mismatch/PUBLIC-OBSERVATIONS.json').read_text(encoding='utf-8'))
        before=json.loads((root/'attempt-01/11/BEFORE.json').read_text(encoding='utf-8'))
        search=copy.deepcopy(next(x['outcome'] for x in obs if x['action']=='dc-boss-search'))
        s=f.scope(before['name'],'590879015',search['request']['terms']);s['alternate_names']=before['aliases']
        search['request']=d.request(s,'discover',terms=s['terms'])
        for receipt in search['receipts']:
            receipt['submitted_at']=s['issued'];receipt['completed_at']=time.time()
        receipts,targets=d.searches(s,search,master=m)
        self.assertEqual(sum(len(x['rows']) for x in receipts),sum(len(x['rows']) for x in search['receipts']))
        self.assertNotIn('400224000629',[x['licenseNumber'] for x in targets])
        self.assertEqual(len(targets),1)
        s.update(receipts=receipts,targets=targets)
        finish=next(x['outcome'] for x in obs if x['action']=='dc-boss-finish')
        payload=copy.deepcopy(next(x for x in finish['details'] if targets[0]['licenseNumber'] in x['public_text']))
        payload['observed_at']=time.time()
        outcome=dict(ok=True,request=d.inspection_requests(s)[0],details=[payload])
        details=d.completed_details(s,outcome)
        result=d.interpret(m,s,details)
        self.assertEqual(result['status'],'Not Registered')
        # The SAME conflicting source record stays fatal when it is relevant.
        badrow=next(r for q in search['receipts'] for r in q['rows'] if r['licenseNumber']=='400224000629')
        relevant=f.scope(badrow['licenseeName'],'123456789')
        _,kept=d.searches(relevant,f.searches(relevant,[badrow]),master=m)
        self.assertEqual(len(kept),1)
        bad=next(x for x in finish['details'] if badrow['licenseNumber'] in x['public_text'])
        with self.assertRaisesRegex(ValueError,'differs from its search row'):d.detail_fields(badrow,bad)

    def test_scope_exclusion_never_overrides_reviewed_aliases_or_ambiguous_names(self):
        org=m.checker.Organization('University of North Example Foundation','123456789')
        other=f.row('University of South Example Alumni Association')
        exact=f.row(org.organization_name)
        unrelated=f.row('University of East Example Foundation')
        self.assertEqual(m.dc_boss_inspection_candidates(org,[exact,other,unrelated]),[exact])
        token=m.REVIEWED_NAME_CONTEXT.set({'123456789':(other['licenseeName'],)})
        try:self.assertIn(other,m.dc_boss_inspection_candidates(org,[other]))
        finally:m.REVIEWED_NAME_CONTEXT.reset(token)
        ambiguous=f.row('University of North Example')
        self.assertIn(ambiguous,m.dc_boss_inspection_candidates(org,[ambiguous]))
        # A second reviewed full institution name prevents an unsupported exclusion.
        token=m.REVIEWED_NAME_CONTEXT.set({'123456789':('University of South Example Foundation',)})
        try:self.assertIn(f.row('University of South Example Foundation'),m.dc_boss_inspection_candidates(org,[f.row('University of South Example Foundation')]))
        finally:m.REVIEWED_NAME_CONTEXT.reset(token)

    def test_500_distinct_inputs_retain_exact_records_complete_negatives_and_detail_guards(self):
        roster=json.loads(Path(os.environ['CC_THREE_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({x['ein'] for x in roster}),500)
        for org in roster:
            s=f.scope(org['name'],org['ein'])
            original=f.row(org['name']);source=f.searches(s,[original])
            receipts,targets=d.searches(s,source,master=m)
            self.assertEqual(len(targets),1)
            local,out=f.model(s,org['name']);self.assertEqual(len(d.completed_details(local,out)),1)
            for old,new in [(org['name'],org['name']+' Different Affiliate'),('400220000271','999999999999')]:
                bad=copy.deepcopy(out);bad['details'][0]['public_text']=bad['details'][0]['public_text'].replace(old,new)
                with self.assertRaises(ValueError):d.completed_details(local,bad)
            negative=f.searches(s,[]);rs,ts=d.searches(s,negative,master=m)
            self.assertEqual(ts,[]);self.assertEqual(len(rs),1)
            negative['receipts'][0]['complete']=False
            with self.assertRaises(ValueError):d.searches(s,negative,master=m)
            scoped=m.checker.Organization('University of North Context Foundation',org['ein'])
            self.assertEqual(m.dc_boss_inspection_candidates(scoped,[f.row('University of South Context Alumni Association')]),[])

if __name__=='__main__':unittest.main()
