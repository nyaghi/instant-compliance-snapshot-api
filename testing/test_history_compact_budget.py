"""Same archive byte limit, every observed receipt retained, all38 states."""
import hashlib,json,os,time,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import registry_snapshot_server as m
from deployment import state_snapshots as ss,search_history as sh,search_observation as observation

class Store:
    def __init__(self):self.saved={}
    def save(self,meta,raw):
        ident=hashlib.sha256(raw).hexdigest();self.saved[ident]=(meta,raw,None);return ident
    def load(self,ident):return self.saved.get(ident)

def observed(name,ein,state,terms,*,batch=True):
    run=ss.CaptureRun(name,ein,state);run.known_names=[]
    token=ss.CURRENT.set(run)
    if state=='KY' and batch:
        try:
            with observation.dataset_scope(terms):pass
        finally:ss.CURRENT.reset(token)
        data=dict(state=state,ein=ein,organization_name=name,status='Not Registered',success=True)
        return run,data
    ss.CURRENT.reset(token)
    for term in terms:
        query=dict(state=state,operation='search',name=term,
            filter_label='Name filter; identity reviewed separately',source_kind='official_dataset')
        if state=='NV':query.update(search_mode='STARTS_WITH',source_kind='state_portal')
        sh.SourceQueryReceipt(run,query).complete(None)
        if state=='NV':run.search_history_receipts[-1]['observed_search_mode']='STARTS_WITH'
    data=dict(state=state,ein=ein,organization_name=name,status='Not Registered',success=True)
    return run,data

class CompactBudget(unittest.TestCase):
    def test_full_reported_worker_preserves_all314_terms_without_larger_limits(self):
        root=Path(os.environ['CC_THREE_ISSUES_SOURCE'])
        b=json.loads((root/'attempt-01/20/BEFORE.json').read_text(encoding='utf-8'))
        ctx=m.REVIEWED_NAME_CONTEXT.set({'136193105':tuple(b['aliases'])});actual=[]
        original=observation.dataset_scope
        def watch(names,**kwargs):
            actual.extend(names)
            return original(names,**kwargs)
        try:
            with patch('socket.socket.connect',side_effect=AssertionError('Offline replay only')),patch.object(m,'trial_identity',return_value={'origin':'offline'}),patch.object(m,'log_event'),patch.dict(os.environ,{'CE_FINAL_FOUR_CHILD':'1'}),patch.object(observation,'dataset_scope',side_effect=watch):
                finished=m.run_state_lookup(b['name'],'13-6193105','KY',capture_source_snapshot=True)
        finally:m.REVIEWED_NAME_CONTEXT.reset(ctx)
        expected=list(dict.fromkeys(actual));self.assertEqual(len(expected),314)
        record=finished['_worker_search_history']
        self.assertLessEqual(len(record['completed']),300)
        self.assertLessEqual(len(json.dumps(record).encode()),150000)
        row={k:v for k,v in finished.items() if not k.startswith('_worker')}
        store=Store();out=sh.attach(record,row,store=store);self.assertTrue(out['search_history_url'])
        ident=out['search_history_url'].split('/')[2];meta,doc,_=sh.loaded(ident,store)
        self.assertEqual([n for e in doc['queries'] for n in e['query']['evaluated_names']],expected)
        self.assertTrue(all(e['returned_rows'] is None for e in doc['queries']))
        self.assertTrue(all(e['outcome']=='Completed official dataset evaluation' for e in doc['queries']))
        pdf=sh.render_pdf(doc);Path(os.environ['CC_THREE_OUTPUT'],'KY-314-NAMES.pdf').write_bytes(pdf)
        Path(os.environ['CC_THREE_OUTPUT'],'KY-FULL-SOURCE-REPLAY.json').write_text(json.dumps(dict(passed=True,status=finished['status'],evaluated_terms=len(expected),batch_receipts=len(record['completed']),record_bytes=len(json.dumps(record).encode()),retained_every_term=True),indent=2),encoding='utf-8')

    def test_500_distinct_inputs_all38_states_preserve_receipt_binding_and_archive_roundtrip(self):
        roster=json.loads(Path(os.environ['CC_THREE_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({x['ein'] for x in roster}),500)
        for org in roster:
            for state in ss.OFFICIAL_HOSTS:
                terms=[org['name'],org['name'].upper(),org['name']+' Public Program']
                run,row=observed(org['name'],org['ein'],state,terms)
                if state=='KY':
                    # Names contain Unicode to exercise UTF-8 rather than escaped character counts.
                    run,row=observed(org['name'],org['ein'],state,[org['name']+f' – modeled variant {i}' for i in range(140)])
                frozen=json.loads(json.dumps(run.search_history_receipts))
                data=sh.finish_worker_history(run,row);record=data['_worker_search_history']
                store=Store();out=sh.attach(record,row,store=store)
                self.assertIn('search_history_url',out,(org,state))
                meta,doc,_=sh.loaded(out['search_history_url'].split('/')[2],store)
                self.assertEqual(doc['ein'],org['ein']);self.assertEqual(doc['state'],state)
                self.assertEqual([q['query'] for q in doc['queries']],[q['query'] for q in frozen])
                if state=='KY':self.assertEqual(len(doc['queries'][0]['query']['evaluated_names']),140)
                self.assertEqual(len(doc['queries']),len(frozen));self.assertEqual(out['status'],row['status'])
                self.assertTrue(all(q['returned_rows'] is None for q in doc['queries']))

    def test_true_byte_and_count_overflow_still_reject_and_interrupted_search_stays_incomplete(self):
        for terms in [['Very long public name '+('x'*970)+str(i) for i in range(150)],['Name '+str(i) for i in range(301)]]:
            run,row=observed('Bound control','123456789','KY',terms,batch=False)
            data=sh.finish_worker_history(run,row)
            self.assertEqual(data['search_history_capture'],'unavailable');self.assertNotIn('_worker_search_history',data)
        run,row=observed('Interrupted','123456789','KY',[])
        sh.SourceQueryReceipt(run,dict(state='KY',operation='search',name='Interrupted',source_kind='official_dataset')).incomplete()
        data=sh.finish_worker_history(run,row);record=data['_worker_search_history']
        self.assertEqual(record['search_failed_receipts'][0]['outcome'],'Completion not confirmed')
        self.assertIsNone(record['search_failed_receipts'][0]['returned_rows'])

    def test_dataset_batch_fields_reject_changed_or_foreign_scope_and_preserve_incomplete_work(self):
        query=dict(state='KY',operation='search',name='First',evaluated_names=['First','Second'],source_kind='official_dataset')
        self.assertEqual(sh.public_query(query,'KY')['evaluated_names'],query['evaluated_names'])
        for change in [dict(name='Changed'),dict(state='LA'),dict(source_kind='state_portal'),dict(operation='detail'),
            dict(evaluated_names=[]),dict(evaluated_names=['First','First']),dict(evaluated_names=['First']+['x'+str(i) for i in range(300)]),
            dict(evaluated_names=['First','x'*1001])]:
            with self.assertRaises(ValueError):sh.public_query(query|change,(query|change)['state'])
        run=ss.CaptureRun('Batch failure','123456789','KY');token=ss.CURRENT.set(run)
        try:
            with self.assertRaises(RuntimeError):
                with observation.dataset_scope(['First','Second']):raise RuntimeError('dataset evaluation interrupted')
        finally:ss.CURRENT.reset(token)
        self.assertEqual(run.search_history_receipts[0]['outcome'],'Completion not confirmed')
        self.assertEqual(run.search_history_receipts[0]['query']['evaluated_names'],['First','Second'])

if __name__=='__main__':unittest.main()
