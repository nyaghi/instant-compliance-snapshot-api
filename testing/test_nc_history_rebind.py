"""Reported NC callbacks through signed master and real worker, offline only.

Native source fields/pixels are immutable. Transport reset, source navigation,
and unavailable external identity corroboration are modeled, not live checks.
"""
import ast
import base64
import copy
from datetime import date
import hashlib
import json
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as c
from deployment import nc_history_rebind as binding, state_snapshots
from testing import run_final_four_continuation_guardrails as signed

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT/'testing/fixtures/nc-session-handoff-20261227'
PRIOR = '9067d6e51ea0beabc4216f1c7b90bb17f3dfb92e'


class HistoryRebind(unittest.TestCase):
    def exercise(self, label, *, prior=False, source_change=None):
        fixture = json.loads((FIXTURES/(label+'.json')).read_text(encoding='utf8'))
        start = fixture['steps'][0]['request']
        originals = [s['request']['evidence'] for s in fixture['steps'] if s['request'].get('evidence')]
        t = signed.ContinuationControls(); t.setUp(); self.addCleanup(t.doCleanups)
        traces = []; job = None; limited = False
        now = max(s['captured_at'] for s in fixture['snapshots'])
        def unavailable(*args, **kwargs):
            raise TimeoutError('Offline external identity source unavailable; no identity invented')
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(c, 'trial_identity', return_value={'origin':t.origin,'permanent_staging':True}),
              patch.object(c, 'date', date),
              patch.object(c, 'identity_fetch', side_effect=unavailable),
              patch.object(c, 'public_profile_for_ein', return_value={}),
              patch.object(socket.socket, 'connect', side_effect=AssertionError('No external network')),
              patch.object(c.time, 'time', return_value=now),
              patch.object(c, 'log_event'),
              patch.object(state_snapshots, 'STORE', state_snapshots.SQLiteStore(Path(folder)/'originals.sqlite'))):
            if prior:
                # Execute the prior deployed function itself, not a simulated
                # failure or modified expected result. Other source code is
                # unchanged; absence of the new hook reproduces its contract.
                text = subprocess.check_output(['git','show',PRIOR+':registry_snapshot_server.py'],cwd=ROOT,text=True,encoding='utf8')
                node = next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef) and n.name=='final_four_connector_advance')
                namespace = dict(vars(c));exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-deployed-master','exec'),namespace)
                old = patch.object(c,'final_four_connector_advance',namespace['final_four_connector_advance']);old.start();self.addCleanup(old.stop)
            code, response = t.request({**start,'evidence_protocol':'nc-selected-history-v1',
                'nc_partial_originals_protocol':'nc-partial-originals-v1','recovery_protocol':'nc-fresh-search-v1'})
            for _ in range(30):
                self.assertEqual(code,200)
                if response['phase']!='search':break
                q = response['query']; entry = {'query':q}
                if label=='catholic-relief' and q.get('name')=='CRS' and not limited:
                    code,response=t.request({'action':'fail','query_id':response['query_id'],
                        'check_token':response['check_token'],'reason':'NY_CONNECTOR_NC_RATE_LIMITED'})
                    self.assertEqual(response['recovery']['action'],'fresh_browser')
                    job=None;limited=True;traces.append({**entry,'modeled_fresh_session':True});continue
                original=next((e for e in originals if e['query']==q),None)
                if original is None and q.get('history')=='selected':
                    original=next(e for e in originals if e['query'].get('identifier')==q['identifier'])
                # The inaccessible EX page has no fabricated profile response.
                failed=label.startswith('communities-in-schools') and q.get('identifier')=='EX000186'
                if original is None and not failed:self.fail('Missing original source callback: '+str(q))
                source={'ok':False,'reason':'NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR'} if failed else {'ok':True,'evidence':{**copy.deepcopy(original),'query':q}}
                if limited and q.get('name')=='CATHOLIC RELIEF' and source_change:
                    # Supplemental adverse control, never qualification data.
                    if source_change=='missing':source['evidence'].update(rows=[],total=0)
                    else:source['evidence']['rows'][0]['profile_url']='https://www.sosnc.gov/online_services/search/charities_profile/99999999'
                snapshot=None
                for s in fixture['snapshots']:
                    if s['query'].get('identifier')==q.get('identifier') and q.get('history')=='profile':
                        raw=(FIXTURES/s['image_file']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),s['image_sha256'])
                        snapshot={k:v for k,v in s.items() if k not in {'image_file','image_sha256'}}
                        snapshot['image']=base64.b64encode(raw).decode()
                executed=subprocess.run(['node',str(ROOT/'testing/replay_nc_worker_step.cjs')],
                    input=json.dumps({'query':q,'source':source,'snapshot':snapshot,'job':job,
                        'profile_source_failure':'NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR' if failed else None,
                        'command_id':response['query_id'],'now_ms':int(now*1000),'remaining_ms':response['lookup_remaining_ms']}),
                    capture_output=True,text=True,encoding='utf8',check=True)
                worker=json.loads(executed.stdout);job=worker['job'];entry.update(error=worker.get('error'),trace=worker['trace']);traces.append(entry)
                result=worker.get('result') or {'ok':False,'reason':worker.get('error')}
                payload={'action':'advance' if result.get('ok') else 'fail','query_id':response['query_id'],'check_token':response['check_token']}
                if result.get('ok'):
                    payload['evidence']=result['evidence']
                    if worker.get('snapshot'):payload['state_snapshot']=worker['snapshot']
                else:payload['reason']=result['reason']
                code,response=t.request(payload)
            self.assertEqual(response['phase'],'complete')
            result=response['result']
            return result,traces

    def test_reported_prior_failure_then_candidate_reacquires_without_weakening_worker(self):
        prior,traces=self.exercise('catholic-relief',prior=True)
        self.assertTrue(any(t.get('error')=='NY_CONNECTOR_INVALID_SEQUENCE' for t in traces))
        self.doCleanups()
        candidate,traces=self.exercise('catholic-relief')
        self.assertFalse(any(t.get('error') for t in traces),traces)
        self.assertEqual(sum(t['query'].get('name')=='CATHOLIC RELIEF' for t in traces),2)
        self.assertNotIn('NY_CONNECTOR_INVALID_SEQUENCE',str(candidate))
        # Missing EIN corroboration stays an identity choice; never auto-accept.
        choices=candidate.get('identity_review',{}).get('candidates',[])
        self.assertEqual([r['identifier'] for r in choices],['EX000097'])
        self.assertTrue(choices[0]['evidence_url'])

    def test_reported_persistent_source_error_retains_original_and_signed_choice(self):
        result,traces=self.exercise('communities-in-schools')
        self.assertTrue(any(t.get('error')=='NY_CONNECTOR_REGISTRY_NC_PROFILE_SOURCE_ERROR' for t in traces))
        self.assertFalse(result['success'])
        review=result['identity_review'];self.assertFalse(review['search_complete'])
        self.assertEqual([r['identifier'] for r in review['candidates']],['SL003439'])
        self.assertTrue(review['candidates'][0]['evidence_url'])
        failed=next(t for t in traces if t.get('error'))
        self.assertEqual(len([x for x in failed['trace'] if x['operation']=='navigate']),2)

    def test_fresh_source_alias_variant_remains_an_unaccepted_choice(self):
        result,traces=self.exercise('communities-in-schools-live-acf')
        self.assertFalse(result['success'])
        self.assertFalse(result['identity_review']['search_complete'])
        choices=result['identity_review']['candidates']
        self.assertEqual([r['identifier'] for r in choices],['SL003439'])
        self.assertEqual(choices[0]['name'],'Communities in Schools Rocky Mount Region')
        self.assertTrue(choices[0]['evidence_url'])

    def test_changed_or_missing_profile_never_reaches_an_unbound_detail(self):
        for change in ['missing','url']:
            with self.subTest(change=change):
                result,traces=self.exercise('catholic-relief',source_change=change)
                self.assertFalse(result['success'])
                self.assertFalse(any(t['query'].get('history')=='selected' for t in traces))
                self.assertFalse(any(t.get('error')=='NY_CONNECTOR_INVALID_SEQUENCE' for t in traces))


if __name__=='__main__':unittest.main()
