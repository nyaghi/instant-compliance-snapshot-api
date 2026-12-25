"""Offline controls for loaded-code evidence and bounded read-only attribution."""
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import tempfile
import json
import threading
import urllib.request
import subprocess
import os
import sys
from http.server import ThreadingHTTPServer
import unittest
from unittest.mock import MagicMock, Mock, patch

from deployment.runtime_build import build_identity
from deployment.durable_queue import Queue


def current():
    def nested():
        return 'MI_EIN_EMPTY_NAME_BUDGET_EXHAUSTED'
    return nested()


def predecessor():
    return 'MI_EIN_EMPTY_LIGHT_NAME_LIMIT'


def set_constants(value):
    return value in {'alpha','beta','gamma','delta','epsilon','zeta','eta','theta'}


class RuntimeBuildTests(unittest.TestCase):
    def test_loaded_fingerprint_is_stable_across_process_hash_seeds(self):
        command=[sys.executable,'-c',
            'from deployment.runtime_build import _code_digest; from testing.capacity_lab.test_runtime_build import set_constants; print(_code_digest(set_constants.__code__))']
        hashes=[subprocess.check_output(command,env={**os.environ,'PYTHONHASHSEED':str(seed)},text=True).strip() for seed in (1,2,42)]
        self.assertEqual(len(set(hashes)),1)

    def test_loaded_code_distinguishes_predecessor_despite_identical_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);(root/'deployment').mkdir()
            source=root/'registry_snapshot_server.py';source.write_bytes(b'current\r\n')
            (root/'deployment/queue_schema.sql').write_text('schema')
            with patch('deployment.runtime_build.ROOT',root), patch.dict('os.environ',{'RENDER_GIT_COMMIT':'a'*40}):
                new=build_identity(SimpleNamespace(search_mi_name_fallback=current))
                old=build_identity(SimpleNamespace(search_mi_name_fallback=predecessor))
                self.assertEqual(new['files'],old['files'])
                self.assertTrue(new['loaded_mi_budget_policy']);self.assertFalse(old['loaded_mi_budget_policy'])
                self.assertNotEqual(new['loaded_mi_sha256'],old['loaded_mi_sha256'])
                source.write_bytes(b'current\n')
                self.assertEqual(new['files'],build_identity()['files'])
                self.assertEqual(new['commit'],'a'*40)

    def test_historical_query_is_bounded_read_only_and_parameterized(self):
        q=Queue.__new__(Queue);q.pool=MagicMock()
        connection=q.pool.connection.return_value.__enter__.return_value
        connection.execute.return_value.fetchall.return_value=[{'owner':'old-instance','build':None}]
        result=q.execution_build_audit('MI',100,200)
        self.assertIsNone(result[0]['build'])
        self.assertEqual(connection.execute.call_args_list[0].args,('SET TRANSACTION READ ONLY',))
        query,params=connection.execute.call_args.args
        self.assertEqual(params,(100,200,'MI'));self.assertIn('LIMIT 100',query)
        self.assertIn('j.owner',query);self.assertNotIn('payload',query)
        for state,start,end in [('MI',0,3601),('MI',0,0),('MI',float('nan'),1),('MI',1,float('inf')),('MI;DROP',1,2)]:
            with self.assertRaises(ValueError):q.execution_build_audit(state,start,end)

    def test_registration_keeps_predecessor_schema_contract(self):
        q=Queue.__new__(Queue);connection=Mock()
        connection.execute.return_value.fetchone.return_value={'source_version':'version'}
        @contextmanager
        def transaction():yield connection,100
        q.transaction=transaction
        q.register_worker('worker','version',12,build={'warm_engine':{'ready':True}})
        calls=connection.execute.call_args_list
        self.assertEqual(calls[1].args[0],'INSERT INTO cc_lab_workers VALUES (%s,%s,%s,%s,false)')
        self.assertIn('cc_lab_worker_builds',calls[2].args[0])

    def test_private_http_audit_dispatches_only_valid_query(self):
        from testing.capacity_lab.test_environment import Base, KEY
        from deployment import performance_lab, state_snapshots
        q=Mock();q.execution_build_audit.return_value=[{'owner':'historical-worker','build':None}]
        master=SimpleNamespace(RegistrySnapshotHandler=Base,APP_VERSION='test-performance-lab')
        with patch.object(state_snapshots,'STORE'):
            server=ThreadingHTTPServer(('127.0.0.1',0),performance_lab.build_handler(master,KEY,durable=q))
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            def get(query,auth=True):
                request=urllib.request.Request(f'http://127.0.0.1:{server.server_port}/api/lab/execution-build-audit?'+query,
                    headers={'Authorization':'Bearer '+KEY} if auth else {})
                try:
                    with urllib.request.urlopen(request,timeout=3) as r:return r.status,json.load(r)
                except urllib.error.HTTPError as e:
                    code=e.code;e.close();return code,None
            try:
                query='state=MI&after=100&before=200'
                self.assertEqual(get(query,False)[0],401);q.execution_build_audit.assert_not_called()
                self.assertEqual(get(query)[1]['jobs'][0]['owner'],'historical-worker')
                q.execution_build_audit.assert_called_once_with('MI',100.,200.)
                for bad in ['state=MI&after=100','state=MI&after=1&before=2&state=CA','state=MI&after=nanx&before=2']:
                    self.assertEqual(get(bad)[0],400)
            finally:server.shutdown();server.server_close();worker.join()


if __name__=='__main__':unittest.main()
