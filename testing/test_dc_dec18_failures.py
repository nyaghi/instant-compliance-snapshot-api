"""Reported Dec18 failures; controlled offline source conditions, not live searches."""
import copy,json,os,time,unittest
from pathlib import Path
from unittest.mock import patch
from testing import test_dc_boss_discovery as base

m,d=base.m,base.d
FIX=Path(__file__).parent/'fixtures'

class Dec18(unittest.TestCase):
    setUp=base.BossDiscovery.setUp

    def test_actual_outward_four_details_reject_only_formatting_on_baseline(self):
        f=json.loads((FIX/'dc-outward-address-20261218.json').read_bytes())
        rows={r['licenseNumber']:r for receipt in f['search']['receipts'] for r in receipt['rows']}
        inspected=f['inspection']
        for target,payload in zip(inspected['request']['targets'],inspected['details']):
            row=d.search_row(rows[target['identifier']])
            fields=d.detail_fields(row,payload)
            self.assertEqual(fields['License Number'],target['identifier'])
            changed=copy.deepcopy(payload)
            changed['public_text']=changed['public_text'].replace(fields['Premise Address'],'999 DIFFERENT STREET')
            with self.assertRaises(ValueError):d.detail_fields(row,changed)

    def test_reported_morgan_plan_covers_every_literal_in_eight_actual_contains_queries(self):
        f=json.loads((FIX/'dc-morgan-plan-20261218.json').read_bytes())
        plan,coverage=m.dc_boss_contains_plan(f['terms'])
        self.assertEqual(len(plan),8)
        self.assertEqual(set(coverage),set(plan))
        for original in f['terms']:
            self.assertTrue(any(original in names and query.casefold() in original.casefold()
                                for query,names in coverage.items()))
        self.assertNotEqual(m.dc_boss_contains_plan(['Al-Ayn Fund','Al Ayn Fund'])[0],['Al-Ayn Fund'])
        self.assertEqual(m.dc_boss_contains_plan(['Alpha Beta','Beta Alpha'])[0],['Alpha Beta','Beta Alpha'])

    def test_actual_lorain_33_names_are_read_before_master_generic_rejection(self):
        actual=json.loads((FIX/'dc-lorain-pagination-20261218.json').read_bytes())
        self.assertEqual(len(actual['rows']),33)
        s=base.scope('Community Foundation of Lorain County','341322781',terms=['COMMUNITY FOUNDATION'])
        s['alternate_names']=['COMMUNITY FOUNDATION OF LORAIN COUNTY','COMMUNITY FOUNDATION']
        rows=[]
        for i,record in enumerate(actual['rows']):
            # Actual public names and identifiers; remaining source fields modeled.
            row=base.row(record['name']);row['licenseNumber']=record['identifier']
            row['licenseId']=f'{i:08x}-3552-4e19-83da-d4ba86be7f0c';rows.append(row)
        outcome=base.searches(s,rows)
        result=d.prepare_details(m,s,outcome)
        self.assertEqual(result['phase'],'complete')
        self.assertEqual(result['result']['status'],'Not Registered')
        self.assertEqual(len(d.searches(s,outcome,master=m)[0][0]['rows']),33)
        rows.append(base.row(s['name']))
        candidate=d.prepare_details(m,s,base.searches(s,rows))
        self.assertEqual(candidate['phase'],'inspect')
        self.assertEqual(len(candidate['request']['targets']),1)
        # Incomplete pages never establish a negative, even if visible names are unrelated.
        bad=base.searches(s,rows);bad['receipts'][0]['complete']=False
        with self.assertRaises(ValueError):d.prepare_details(m,s,bad)
        many=[dict(base.row(s['name']),licenseNumber=str(400220000000+i)) for i in range(21)]
        with self.assertRaises(ValueError):d.prepare_details(m,s,base.searches(s,many))

    def test_500_distinct_master_plans_formatting_positives_negatives_and_adverse_controls(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({r['ein'] for r in roster}),500)
        proof=[]
        for item in roster:
            plan=d.start(m,dict(organization_name=item['name'],ein=item['ein'],alternate_names=item.get('aliases',[])),['local@example.test','local-device'])
            scope=m.identity_review_unpack(plan['token'],'local@example.test','local-device')
            self.assertTrue(all(any(q.casefold() in original.casefold() for q in scope['terms']) for original in scope['original_terms']))
            self.assertEqual(set(scope['contains_coverage']),set(scope['terms']))
            complete=base.searches(scope,[])
            self.assertEqual(d.prepare_details(m,scope,complete)['result']['status'],'Not Registered')
            bad=copy.deepcopy(complete);bad['receipts'].pop()
            with self.assertRaises(ValueError):d.prepare_details(m,scope,bad)
            positive,outcome=base.model(base.scope(item['name'],item['ein']),item['name'])
            positive['targets'][0]['licenseeAddress']['fullAddress']=positive['targets'][0]['licenseeAddress']['fullAddress'].replace(',', ' ,  ')
            details=d.completed_details(positive,outcome)
            self.assertEqual(d.interpret(m,positive,details)['status'],'Current')
            for field in ['License Number','Premise Address','Expiration Date']:
                wrong=copy.deepcopy(outcome)
                parsed=d.detail_fields(positive['targets'][0],wrong['details'][0])
                wrong['details'][0]['public_text']=wrong['details'][0]['public_text'].replace(parsed[field],
                    '999999999999' if field=='License Number' else '999 Different Street' if field=='Premise Address' else '01/01/2040')
                with self.assertRaises(ValueError):d.completed_details(positive,wrong)
            proof.append(dict(ein=item['ein'],name=item['name'],original_terms=len(scope['original_terms']),
                              queries=len(scope['terms']),complete_negative=True,formatting_positive=True,
                              missing_query_rejected=True,number_address_period_changes_rejected=True))
        if os.environ.get('CC_DC_DEC18_PROOF'):
            Path(os.environ['CC_DC_DEC18_PROOF']).write_text(json.dumps(dict(passed=True,distinct_DC_organizations=500,
                live_searches=0,mode='Offline controlled source conditions through actual master',rows=proof),indent=2))

    def test_validation_codes_do_not_disclose_unrecognized_payloads(self):
        self.assertEqual(d.validation_code(ValueError('DC license detail differs from its search row')),'DC_DETAIL_ROW_MISMATCH')
        self.assertEqual(d.validation_code(ValueError('secret token or raw payload')),'DC_EVIDENCE_VALIDATION_FAILED')

if __name__=='__main__':unittest.main()
