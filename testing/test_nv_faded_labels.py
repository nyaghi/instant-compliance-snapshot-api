"""Reject original veiled labels even after the central loading arc disappears."""
import ast, base64, copy, hashlib, json, os, socket, subprocess, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image
from deployment import nv_snapshot_quality as quality, state_snapshots as snapshots
from testing.test_nv_empty_shell_pixels import painted, encoded

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'testing/fixtures/nv-faded-labels-20261216.jpeg'
META = json.loads(FIXTURE.with_suffix('.json').read_bytes())
URL = 'https://orion.nv.gov/portal/public/#/public/nvsos/en/CaseXscreen?screen=Manage-Business&id=d90dcab2-8275-43b1-8983-569db7bcabd2'

class FadedLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = subprocess.check_output(['git', 'show', 'fbf85bf:deployment/nv_snapshot_quality.py'], cwd=ROOT).decode()
        old = next(n for n in ast.parse(cls.baseline).body if getattr(n, 'name', '') == 'is_loading_frame')
        namespace = {}
        exec(compile(ast.Module(body=[old], type_ignores=[]), 'YV-quality', 'exec'), namespace)
        cls.old = staticmethod(namespace['is_loading_frame'])

    def setUp(self):
        guard = patch.object(socket.socket, 'connect', side_effect=AssertionError('No live source queries'))
        guard.start(); self.addCleanup(guard.stop)

    def test_exact_original_rejected_without_modifying_bytes(self):
        self.assertEqual(hashlib.sha256(FIXTURE.read_bytes()).hexdigest(), META['original_image_sha256'])
        with Image.open(FIXTURE) as image:
            self.assertFalse(self.old(image, check_detail_panel=True))
            self.assertTrue(quality.is_loading_frame(image, check_detail_panel=True))
            self.assertEqual(quality.is_loading_frame(image), self.old(image))

    def test_healthy_originals_sparse_records_and_later_views_preserved(self):
        controls = json.loads((ROOT/'testing/fixtures/nv-painted-controls-20261215.json').read_bytes())
        controls += json.loads((ROOT/'testing/fixtures/nv-thin-spinner-controls-20261215.json').read_bytes())
        self.assertEqual(len(controls), 5)
        for row in controls:
            path = ROOT/'testing/fixtures'/row['image']
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row['sha256'])
            with Image.open(path) as image:
                self.assertFalse(quality.is_loading_frame(image, check_detail_panel=True))
        for sparse in [True, False]:
            for background in ['white', (233,241,244), (245,245,245)]:
                image = painted({'name':'A sparse bound organization'}, 'NV1234', background, sparse)
                self.assertFalse(quality.is_loading_frame(image, check_detail_panel=True))
                self.assertEqual(quality.is_loading_frame(image), self.old(image))

    def test_scope_only_first_panel_predicate(self):
        before, after = ast.parse(self.baseline), ast.parse((ROOT/'deployment/nv_snapshot_quality.py').read_text())
        old = next(n for n in before.body if getattr(n,'name','') == 'is_loading_frame')
        for i, node in enumerate(after.body):
            if getattr(node,'name','') == 'is_loading_frame': after.body[i] = old
        self.assertEqual(ast.dump(after), ast.dump(before))
        for name in ['registry_snapshot_server.py','deployment/state_snapshots.py','deployment/staging_connector/state-snapshot-worker.js',
                     'deployment/staging_connector/registry-worker.js','deployment/staging_connector/registry-content.js',
                     'deployment/post-run-recovery.js','web-staging/optimized-workflows.js']:
            prior = subprocess.check_output(['git','show','fbf85bf:'+name],cwd=ROOT).decode().replace('\r\n','\n')
            self.assertEqual((ROOT/name).read_text(encoding='utf8'),prior,name)

    @unittest.skipUnless(os.getenv('CC_NV_ROSTER500'), 'Recorded roster required')
    def test_500_distinct_bound_organizations_reject_faded_and_keep_recovery_fences(self):
        roster = json.loads(Path(os.environ['CC_NV_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500); self.assertEqual(len({r['ein'] for r in roster}),500)
        bad = base64.b64encode(FIXTURE.read_bytes()).decode(); rows=[]
        with tempfile.TemporaryDirectory() as tmp, patch.object(snapshots,'STORE',snapshots.SQLiteStore(Path(tmp)/'archive.db')):
            for i, org in enumerate(roster):
                identifier = 'NV'+str(96000000+i)
                query = dict(state='NV',operation='detail',identifier=identifier)
                evidence = {'fields':{'Entity Name':org['name'],'NV Business ID':identifier}}
                original = dict(state='NV',ein=org['ein'],matched_registry_name=org['name'],matched_registry_identifier=identifier,status='Revoked')
                record = dict(state='NV',ein=org['ein'],organization_name=org['name'],issued=time.time()-5,expires=time.time()+60,
                              completed=[dict(query=query,evidence=evidence)])
                image = dict(query=query,public_text=org['name']+' '+identifier,source_url=URL,captured_at=time.time(),image=bad)
                snapshots.connector_archive(record,dict(query_id='first',state_snapshot=image,evidence=evidence),query,evidence)
                self.assertEqual(record['nv_loading_frames'],[identifier]); self.assertFalse(record.get('source_snapshots'))
                packed={}
                def pack(value): packed.update(copy.deepcopy(value)); return 'local-fixture'
                master=SimpleNamespace(ny_connector_pack=pack,final_four_clean_evidence=lambda v,q:v)
                followup=quality.prepare(master,record,selected=record['completed'][0],result=original)
                self.assertEqual(followup['nv_followup_ms'],14000);self.assertEqual(packed['nv_settled_result'],original)
                self.assertIsNone(quality.prepare(master,dict(record,expires=time.time()+2)))
                self.assertIsNone(quality.prepare(master,packed))
                payload=dict(query_id=followup['query_id'],state_snapshot=image,evidence=evidence)
                self.assertFalse(quality.finish(master,copy.deepcopy(packed),dict(payload,query_id='foreign'),'advance'))
                exhausted=copy.deepcopy(packed);self.assertTrue(quality.finish(master,exhausted,payload,'advance'))
                self.assertFalse(exhausted.get('source_snapshots'));self.assertIsNone(quality.prepare(master,exhausted))
                payload['state_snapshot']={**image,'image':encoded(painted(org,identifier))}
                self.assertTrue(quality.finish(master,packed,payload,'advance'))
                linked=snapshots.attach_links(original,packed['source_snapshots'])
                self.assertEqual(linked['status'],original['status']);self.assertEqual(linked['matched_registry_identifier'],identifier)
                self.assertTrue(linked['evidence_url'].startswith('/state-snapshots/'))
                self.assertEqual(packed['completed'],record['completed'])
                rows.append(dict(name=org['name'],ein=org['ein'],faded_rejected=True,healthy_bound_image=True,one_recovery_only=True,status_unchanged=True))
        proof=dict(passed=True,state='NV',distinct_organizations=len(rows),controlled_publication_outcomes=1000,live_searches=0,
                   original_faded_image_sha256=META['original_image_sha256'],healthy_original_controls=5,rows=rows)
        if os.getenv('CC_NV_FADED_PROOF500'):Path(os.environ['CC_NV_FADED_PROOF500']).write_text(json.dumps(proof,indent=2))

if __name__ == '__main__':unittest.main(verbosity=2)
