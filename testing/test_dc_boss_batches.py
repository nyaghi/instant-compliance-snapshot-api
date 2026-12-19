"""Offline signed inspection batching; no matching or deadline exceptions."""
import copy,json,os,time,unittest
from pathlib import Path
from unittest.mock import patch
from testing import test_dc_boss_discovery as f
from deployment import dc_boss_discovery as d
import registry_snapshot_server as m

def make_rows(name,count=31):
    rows=[]
    for i in range(count):
        row=f.row(name);row['licenseNumber']=str(400220000271+i)
        row['licenseId']=f'{i:08x}-0000-4000-8000-000000000001';rows.append(row)
    return rows

def outcomes(scope):
    batches=[]
    for request in d.inspection_requests(scope):
        details=[]
        for target in request['targets']:
            fields=d.detail_fields(f.row(),f.FIXTURE['detail'])
            fields.update(Licensee=target['name'],**{'License Number':target['identifier']})
            details.append(dict(url=f.FIXTURE['detail']['url'],public_text=f.text(fields),observed_at=time.time()))
        batches.append(dict(ok=True,request=request,details=details))
    return dict(inspection_batches=batches)

class InspectionBatches(unittest.TestCase):
    def setUp(self):f.BossDiscovery.setUp(self)

    def test_500_distinct_inputs_keep_all_31_targets_and_require_every_signed_batch(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({x['ein'] for x in roster}),500)
        proof=[]
        for item in roster:
            s=f.scope(name=item['name'],ein=item['ein']);rows=make_rows(item['name'])
            prepared=d.prepare_details(m,s,f.searches(s,rows))
            self.assertEqual([len(r['targets']) for r in prepared['requests']],[20,11])
            scoped=m.identity_review_unpack(prepared['token'],*s['owner'])
            self.assertEqual(len(scoped['targets']),31)
            self.assertEqual({r['expires_at'] for r in prepared['requests']},{s['source_expires']})
            self.assertEqual({r['issued_at'] for r in prepared['requests']},{s['issued']})
            out=outcomes(scoped)
            self.assertEqual(len(d.completed_details(scoped,out)),31)
            with patch.object(d,'interpret',return_value=(dict(success=True,status='Delinquent'),[],None)) as interpret:
                reply=d.finish_inspection(m,scoped,out)
                self.assertEqual(reply['result']['status'],'Delinquent')
                self.assertEqual(len(interpret.call_args.args[2]),31)
            for mode in ['missing','reordered','other-ein','other-run','changed-clock','truncated','late']:
                bad=copy.deepcopy(out)
                if mode=='missing':bad['inspection_batches'].pop()
                elif mode=='reordered':bad['inspection_batches'].reverse()
                elif mode=='other-ein':bad['inspection_batches'][1]['request']['ein']='999999999'
                elif mode=='other-run':bad['inspection_batches'][1]['request']['run_id']='b'*32
                elif mode=='changed-clock':bad['inspection_batches'][1]['request']['expires_at']+=1
                elif mode=='truncated':bad['inspection_batches'][1]['details'].pop()
                else:bad['inspection_batches'][1]['details'][0]['observed_at']=s['source_expires']+1
                with patch.object(d,'interpret') as interpret:
                    with self.assertRaises(ValueError):d.finish_inspection(m,scoped,bad)
                    interpret.assert_not_called()
            # A blocked later batch preserves uncertainty and completed search history.
            failed=copy.deepcopy(out);failed['inspection_batches'][1]=dict(ok=False,
                request=prepared['requests'][1],reason='source_verification_required')
            with patch.object(d,'attach_receipts',side_effect=lambda scope,result,**kw:result),patch.object(d,'interpret') as interpret:
                reply=d.finish_inspection(m,scoped,failed)
                self.assertFalse(reply['result']['success']);self.assertNotEqual(reply['result']['status'],'Not Registered')
                interpret.assert_not_called()
            proof.append(dict(ein=item['ein'],targets=31,batches=[20,11],one_deadline=True,adverse_controls=8))
        if os.environ.get('CC_DC_BATCH_PROOF'):
            Path(os.environ['CC_DC_BATCH_PROOF']).write_text(json.dumps(dict(passed=True,distinct_organizations=500,live_checks=0,rows=proof),indent=2),encoding='utf-8')

    def test_reported_30_source_rows_survive_in_two_requests_without_affiliate_pruning(self):
        p=Path(os.environ['CC_DC_BATCH_SOURCE'])
        rows=[]
        for raw in json.loads(p.read_text())['data']['licensingResults']:
            row={k:raw[k] for k in f.FIELDS};row['licenseeName']=row['licenseeName'].strip()
            row['licenseeAddress']={k:raw['licenseeAddress'].get(k) for k in f.ADDRESS};rows.append(row)
        s=f.scope(name='RONALD MCDONALD HOUSE CHARITIES OF THE PHILADELPHIA REGION',ein='237377505')
        result=d.prepare_details(m,s,f.searches(s,rows))
        self.assertEqual([len(r['targets']) for r in result['requests']],[20,10])
        self.assertEqual({r['licenseNumber'] for r in rows},{t['identifier'] for r in result['requests'] for t in r['targets']})

    def test_existing_small_plan_and_total_bound_are_preserved(self):
        for count in [1,20]:
            s=f.scope();r=d.prepare_details(m,s,f.searches(s,make_rows(s['name'],count)))
            self.assertIn('request',r);self.assertNotIn('requests',r)
            scoped=m.identity_review_unpack(r['token'],*s['owner'])
            out=outcomes(scoped)['inspection_batches'][0]
            self.assertEqual(len(d.completed_details(scoped,out)),count)
        s=f.scope()
        with self.assertRaises(ValueError):d.searches(s,f.searches(s,make_rows(s['name'],101)))
