"""Exact same-owner/EIN queue conflict is transport backpressure, not bad input."""
import ast,io,json,os,socket,subprocess,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import registry_snapshot_server as c
from deployment import staging_workflows as w
from deployment.durable_queue import Conflict

ROOT=Path(__file__).resolve().parents[1]
STATES=['AK','AR','CA','CO','CT','DC','FL','HI','KS','KY','LA','MA','MD','ME','MI','MN','NH','NJ','OH','OR','PA','RI','SC','VA','WA','WI','WV']
BUSY='This organization already has different work in progress'
CASE={'name':'Association for Women in Mathematics, Inc.','ein':'237354959','aliases':[]}
TRIAL={'origin':'https://charityclarity-final-four-29-2.onrender.com','permanent_staging':True}

class Admission(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','deeeafc:deployment/staging_workflows.py'],cwd=ROOT).decode('utf8')
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='handle')
        ns=dict(w.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'before-admission','exec'),ns)
        cls.old=staticmethod(types.FunctionType(ns['handle'].__code__,w.__dict__,argdefs=ns['handle'].__defaults__))
        cls.old.__kwdefaults__={'trial_queue':None}

    def setUp(self):
        for p in [patch('deployment.lab_identity.trial_identity',return_value=TRIAL),
                  patch.object(w,'enabled',return_value=False),patch.object(c,'staging_access_error',return_value=None),
                  patch.object(c,'is_verified_internal_passcode',return_value=True),
                  patch.object(c,'NY_CONNECTOR_SIGNING_KEY','fixture-admission-'*4)]:
            p.start();self.addCleanup(p.stop)
        self.unexpected=[]
        def deny(*a,**kw):self.unexpected.append(a);raise AssertionError('No network in gateway local gate')
        p=patch.object(socket.socket,'connect',deny);p.start();self.addCleanup(p.stop)

    def invoke(self,case=CASE,state='CT',*,exc=None,handler_function=None,queue=None,action='start'):
        data=dict(action=action,organization_name=case['name'],ein=case['ein'],alternate_names=case.get('aliases',[]),
                  states=[state],mode='standard',request_id='11111111-1111-1111-1111-111111111111',
                  consent=True,email='fixture@compliance-express.com',admin_passcode='fixture',device_id='fixture-owner')
        raw=json.dumps(data).encode();h=Mock(headers={'Content-Length':str(len(raw))},rfile=io.BytesIO(raw))
        queue=queue or Mock()
        if exc is not None:queue.submit.side_effect=exc
        else:queue.submit.return_value=('aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee',True)
        (handler_function or w.handle)(c,h,trial_queue=queue)
        self.assertFalse(self.unexpected)
        return h._send_json.call_args.args,queue

    def test_actual_CT_conflict_previously_became_invalid_workflow(self):
        fixture=json.loads((ROOT/'testing/fixtures/postrun-ct-admission-race-20261215.json').read_bytes())
        self.assertLess(fixture['CT_recovery_finished_epoch'],fixture['parent_finished_epoch'])
        self.assertEqual(fixture['CT_retry_workflows_admitted'],0)
        before,_=self.invoke(exc=Conflict(BUSY),handler_function=self.old)
        after,_=self.invoke(exc=Conflict(BUSY))
        self.assertEqual(before[0],400);self.assertEqual(after[0],409)
        self.assertEqual(after[1]['code'],'WORKFLOW_ADMISSION_BUSY')
        self.assertNotIn('token',after[1])

    def test_other_conflicts_bad_input_and_owner_authentication_do_not_wait(self):
        for error in [Conflict('Idempotency key was used for different inputs'),
                      Conflict('Queue release mismatch'),ValueError(BUSY),TypeError(BUSY)]:
            args,_=self.invoke(exc=error);self.assertEqual(args[0],400)
            self.assertNotIn('code',args[1])
        with patch.object(c,'staging_access_error',return_value='denied'):
            args,q=self.invoke(exc=Conflict(BUSY));self.assertEqual(args[0],403);q.submit.assert_not_called()

    def test_other_trial_and_protected_staging_keep_original_error(self):
        with patch('deployment.lab_identity.trial_identity',return_value={'origin':TRIAL['origin']}):
            args,_=self.invoke(exc=Conflict(BUSY));self.assertEqual(args[0],400)
        with patch('deployment.lab_identity.trial_identity',return_value=None):
            args,_=self.invoke(exc=Conflict(BUSY));self.assertEqual(args[0],503)

    def test_success_keeps_signed_owner_input_aliases_and_idempotency(self):
        args,q=self.invoke();self.assertEqual(args[0],200)
        token=args[1]['token'];record=w.unpack(c,token,['fixture@compliance-express.com','fixture-owner'])
        self.assertEqual(record['ein'],CASE['ein']);self.assertEqual(record['states'],['CT'])
        first=q.submit.call_args.args;self.invoke(queue=q);self.assertEqual(q.submit.call_args.args[1],first[1])
        with self.assertRaises(ValueError):w.unpack(c,token,['different-owner','fixture-owner'])

    def test_master_queue_and_collector_are_byte_unchanged(self):
        for name in ['registry_snapshot_server.py','deployment/durable_queue.py','deployment/post-run-recovery.js',
                     'deployment/staging_connector/registry-content.js','deployment/staging_connector/registry-worker.js']:
            old=subprocess.check_output(['git','show','deeeafc:'+name],cwd=ROOT).decode('utf8').replace('\r\n','\n')
            self.assertEqual((ROOT/name).read_text(encoding='utf8').replace('\r\n','\n'),old,name)

    @unittest.skipUnless(os.getenv('CC_ADMISSION_ROSTER500'),'Recorded roster required')
    def test_500_distinct_organizations_each_backend_state(self):
        roster=json.loads(Path(os.environ['CC_ADMISSION_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({x['ein'] for x in roster}),500)
        counts={state:0 for state in STATES}
        for case in roster:
            for state in STATES:
                busy,q=self.invoke(case,state,exc=Conflict(BUSY));self.assertEqual(busy[0],409)
                self.assertEqual(q.submit.call_count,1)
                ok,q=self.invoke(case,state);self.assertEqual(ok[0],200)
                request=q.submit.call_args.args[2]
                self.assertEqual(request['states'],[state]);self.assertEqual(request['ein'],case['ein'])
                self.assertEqual(request['alternate_names'],case.get('aliases',[]));counts[state]+=1
        if os.getenv('CC_ADMISSION_GATEWAY_PROOF500'):
            Path(os.environ['CC_ADMISSION_GATEWAY_PROOF500']).write_text(json.dumps(dict(passed=True,
              distinct_organizations_per_state=counts,controlled_gateway_calls=500*len(STATES)*2,
              live_searches=0,unexpected_network_attempts=len(self.unexpected)),indent=2))

if __name__=='__main__':unittest.main(verbosity=2)
