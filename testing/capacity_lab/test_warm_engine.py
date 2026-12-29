"""Linux build gate: actual forkserver isolation and process-tree termination.

Public registries are stubbed; normalization and the task lifetime are real.
Runs in a separate build process, never in the live supervisor.
"""
import json
import hashlib
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]

def isolation_fixture_asset(state,relative):
    """Hash-bound offline assets for process tests, independent of wall-clock age.

    Freshness/refresh behavior is covered by the downloadable-data guardrails.
    A process-tree test must not fetch a live registry when a bundled fixture ages.
    This override is installed only inside the disposable forked TEST child.
    """
    manifest=json.loads((ROOT/'downloadable-state-data.json').read_text(encoding='utf-8'))
    entries=manifest.get('states',{}).get(state,{}).get('assets',[])
    asset=next((x for x in entries if x.get('path')==relative),None)
    if asset is None:return None
    path=(ROOT/relative).resolve()
    if not path.is_relative_to(ROOT.resolve()) or not path.is_file():raise AssertionError('Isolation fixture asset missing or outside checkout')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=asset['sha256']:raise AssertionError('Isolation fixture checksum mismatch')
    return path

class FixtureAssetsTests(unittest.TestCase):
    def test_fixture_age_does_not_trigger_network_and_checksum_is_required(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);asset=root/'source.json';asset.write_text('["offline"]')
            manifest={'states':{'NH':{'downloaded_at':'2000-01-01','assets':[{'path':'source.json','sha256':hashlib.sha256(asset.read_bytes()).hexdigest()}]}}}
            (root/'downloadable-state-data.json').write_text(json.dumps(manifest))
            with patch(__name__+'.ROOT',root):
                self.assertEqual(isolation_fixture_asset('NH','source.json'),asset)
                asset.write_text('corrupt')
                with self.assertRaises(AssertionError):isolation_fixture_asset('NH','source.json')
                self.assertIsNone(isolation_fixture_asset('NH','unknown.json'))

def fixture(job,output,log,ready,supervisor,env):
    from deployment.queue_engine import prepare_forked_child,run_job
    warmed=prepare_forked_child(log,ready,env)
    master=warmed.master
    master.weekly_asset=isolation_fixture_asset
    nh_rows,_=master.nh_download_live_pdf_records()
    nh_first=nh_rows[0]['registry_name']
    # A task mutation must never leak back into the fork template or next task.
    nh_rows[0]['registry_name']='CHILD-ONLY-MUTATION'
    ks=master.load_ks_weekly_checker()
    hits=ks.records_from_workbook_bytes.cache_info().hits
    ks.load_live_records()
    ks_reused=ks.records_from_workbook_bytes.cache_info().hits>hits
    or_hits=master.or_snapshot_index_from_bytes.cache_info().hits
    or_preloaded=master.or_snapshot_index_from_bytes.cache_info().currsize>0
    _,or_names,or_periods=master.validated_or_snapshot_index()
    or_first_read_reused=master.or_snapshot_index_from_bytes.cache_info().hits>or_hits
    # The real template correctly skips stale publications. This child uses
    # hash-bound offline fixture assets, so its first read may be cold. Check
    # inheritance against the actual pristine cache, then check ordinary reuse.
    or_hits=master.or_snapshot_index_from_bytes.cache_info().hits
    master.validated_or_snapshot_index()
    or_reused=master.or_snapshot_index_from_bytes.cache_info().hits>or_hits
    or_ein=next(k for k in or_periods if len(k)==9)
    original_or_name=or_periods[or_ein][6]
    returned=master.or_snapshot_row_for_ein(or_ein)
    returned[6]='CHILD-ONLY-MUTATION'
    or_unchanged=master.or_snapshot_row_for_ein(or_ein)[6]==original_or_name
    ky_path=master.weekly_asset('KY','downloadable-data/KY-records.json')
    ky_name=json.loads(ky_path.read_text(encoding='utf-8'))[0][1]
    ky_name=master.ky_registry_name_variants(ky_name)[0]
    ky_hits=master.normalized_match_name.cache_info().hits
    master.normalized_match_name(ky_name)
    ky_reused=master.normalized_match_name.cache_info().hits>ky_hits
    def blocked(*args,**kwargs):raise AssertionError('No network in warm isolation controls')
    socket.getaddrinfo=blocked
    def registry(name,ein,state):
        prior_profile=bool(master.PUBLIC_PROFILE_CACHE) or bool(master.SALES_PROFILE_CONTEXT.get())
        master.PUBLIC_PROFILE_CACHE[ein]={'organization':{'ein':ein}}
        prior=getattr(master,'_warm_test_previous_organization',None)
        master._warm_test_previous_organization=ein
        if job.get('hang'):
            child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])
            ready = Path(output+'.descendant')
            pending = Path(output+'.descendant.tmp')
            pending.write_text(str(child.pid))
            pending.replace(ready)
            time.sleep(60)
        return {'ein':ein,'state':state,'status':'Current','app_version':master.APP_VERSION,
            'matched_registry_name':name,'aliases':master.known_names_for_ein(ein),
            'registration_date':'2001-02-03','last_renewal_date':'2025-12-31',
            'source_first_name':nh_first,'ks_reused':ks_reused,'or_preloaded':or_preloaded,'or_first_read_reused':or_first_read_reused,'or_reused':or_reused,'or_unchanged':or_unchanged,'ky_reused':ky_reused,'previous_organization':prior,'previous_profile':prior_profile,'pid':os.getpid(),'private_group':os.getpgrp()==os.getpid(),
            'secret_keys_present':[k for k in ('CE_LAB_DATABASE_URL','CE_TEST_DATABASE_URL','RENDER_API_KEY') if k in os.environ],
            'context_before':dict(master.REVIEWED_NAME_CONTEXT.get())}
    with patch.object(master,'run_single_state_lookup_reliably',side_effect=registry):
        run_job(job,output,supervisor_pid=job.get('test_supervisor',supervisor),warmed=warmed)


def fail_before_ready(*args):
    raise RuntimeError('Intentional pre-readiness failure')


@unittest.skipUnless(sys.platform.startswith('linux'),'Linux forkserver controls run in the Render build')
class WarmEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config=json.loads((ROOT/'deployment/performance-lab-env.json').read_text())
        # Deterministic lab-only test environment; no actual credential needed.
        config.update(CE_LAB_DURABLE_QUEUE='0',CE_LAB_ACCESS_KEY='offline-warm-control-'+'x'*40,
            RENDER_SERVICE_ID='srv-d8u0hsu7r5hc73aqfsg0')
        os.environ.update(config)
        cls.env=dict(os.environ)
        for key in ('CE_LAB_DATABASE_URL','CE_TEST_DATABASE_URL','RENDER_API_KEY'):
            cls.env.pop(key,None)
        cls.version=config['CE_APP_VERSION']

    def job(self,ein='123456789',aliases=None,**kwargs):
        return {'state':'CO','version':self.version,'run_seconds':15,
            '_deadline_monotonic':time.monotonic()+15,
            'payload':{'ein':ein,'organization_name':'Fixture '+ein,'alternate_names':aliases or []},**kwargs}

    def start(self,folder,job,entry=fixture):
        from deployment.queue_worker import ForkProcessTree
        output=Path(folder)/'result.json'
        tree=ForkProcessTree(job,output,folder,self.env,target=entry)
        self.addCleanup(tree.stop)
        return tree,output

    def result(self,folder,job):
        tree,output=self.start(folder,job)
        end=time.monotonic()+10
        while not output.exists() and tree.poll() is None and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(output.exists(),(Path(folder)/'task.log').read_text())
        result=json.loads(output.read_text())
        tree.stop()
        return result

    def test_pristine_template_distinct_processes_and_preserved_result_fields(self):
        results=[]
        for ein,aliases in [('123456789',['Reviewed DBA']),('987654321',[])]:
            with tempfile.TemporaryDirectory() as folder:results.append(self.result(folder,self.job(ein,aliases)))
        self.assertNotEqual(results[0]['pid'],results[1]['pid'])
        self.assertEqual(results[0]['lab_task_metrics']['template_pid'],results[1]['lab_task_metrics']['template_pid'])
        for r in results:
            self.assertTrue(r['lab_task_metrics']['engine_preloaded']);self.assertTrue(r['private_group'])
            self.assertNotEqual(r['source_first_name'],'CHILD-ONLY-MUTATION');self.assertTrue(r['ks_reused'])
            self.assertEqual(r['or_first_read_reused'],r['or_preloaded'])
            self.assertTrue(r['or_reused']);self.assertTrue(r['or_unchanged'])
            self.assertTrue(r['ky_reused'])
            self.assertIsNone(r['previous_organization']);self.assertFalse(r['previous_profile']);self.assertEqual(r['secret_keys_present'],[])
            self.assertEqual(r['registration_date'],'2001-02-03');self.assertEqual(r['last_renewal_date'],'2025-12-31')
            self.assertEqual(list(r['context_before']),[r['ein'].replace('-','')])
        self.assertEqual(results[0]['aliases'],['Reviewed DBA']);self.assertEqual(results[1]['aliases'],[])

    def test_startup_readiness_reuses_the_same_pristine_template(self):
        from deployment.queue_worker import warm_task_engine
        proof=warm_task_engine(self.version,self.env)
        self.assertTrue(proof['ready'])
        self.assertTrue(proof['build']['loaded_mi_budget_policy'])
        self.assertEqual(len(proof['build']['loaded_mi_sha256']),64)
        from deployment.runtime_build import build_identity
        self.assertEqual(proof['build']['files'],build_identity()['files'])
        with tempfile.TemporaryDirectory() as folder:
            result=self.result(folder,self.job())
        self.assertEqual(proof['template_pid'],result['lab_task_metrics']['template_pid'])
        self.assertIsNone(result['previous_organization'])
        self.assertFalse(result['previous_profile'])
        self.assertEqual(result['secret_keys_present'],[])

    def test_cancellation_kills_browser_descendants_before_release(self):
        from deployment.queue_worker import process_running,group_running
        with tempfile.TemporaryDirectory() as folder:
            tree,output=self.start(folder,self.job(hang=True))
            descendant=Path(str(output)+'.descendant');end=time.monotonic()+8
            while not descendant.exists() and time.monotonic()<end:time.sleep(.02)
            self.assertTrue(descendant.exists());pid=int(descendant.read_text())
            self.assertTrue(process_running(pid));tree.stop()
            self.assertFalse(process_running(pid));self.assertFalse(group_running(tree.pid))
            self.assertFalse(output.exists())

    def test_absolute_budget_includes_startup(self):
        from deployment.queue_worker import group_running
        with tempfile.TemporaryDirectory() as folder:
            tree,output=self.start(folder,self.job(hang=True,_deadline_monotonic=time.monotonic()+1))
            end=time.monotonic()+5
            while tree.poll() is None and time.monotonic()<end:time.sleep(.05)
            self.assertIsNotNone(tree.poll());tree.stop()
            self.assertFalse(group_running(tree.pid));self.assertFalse(output.exists())

    def test_lost_supervisor_terminates_child(self):
        with tempfile.TemporaryDirectory() as folder:
            tree,output=self.start(folder,self.job(hang=True,test_supervisor=99999999))
            end=time.monotonic()+4
            while tree.poll() is None and time.monotonic()<end:time.sleep(.05)
            self.assertIsNotNone(tree.poll());self.assertFalse(output.exists())
            tree.stop()

    def test_bad_version_and_unsupported_state_cannot_write_result(self):
        for change in ({'version':'wrong'},{'state':'XX'}):
            with self.subTest(change=change),tempfile.TemporaryDirectory() as folder:
                tree,output=self.start(folder,self.job(**change));end=time.monotonic()+5
                while tree.poll() is None and time.monotonic()<end:time.sleep(.02)
                self.assertIsNotNone(tree.poll());self.assertFalse(output.exists());tree.stop()

    def test_failed_start_does_not_poison_next_job(self):
        from deployment.queue_worker import ForkProcessTree
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises((EOFError,RuntimeError)):
                ForkProcessTree(self.job(),Path(folder)/'result.json',folder,self.env,target=fail_before_ready)
            self.assertEqual(self.result(folder,self.job())['status'],'Current')


if __name__=='__main__':unittest.main(verbosity=2)
