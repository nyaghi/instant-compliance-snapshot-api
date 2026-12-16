"""Reject the exact thin loading arc missed by the original pixel threshold."""
import ast
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image
from deployment import nv_snapshot_quality as quality, state_snapshots as snapshots
from testing.test_nv_empty_shell_pixels import painted, encoded

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'testing/fixtures/nv-thin-spinner-20261215.jpeg'
META=json.loads(FIXTURE.with_suffix('.json').read_bytes())
URL='https://orion.nv.gov/portal/public/#/public/nvsos/en/CaseXscreen?screen=Manage-Business&id=8442c7f1-9721-4f2a-b268-0a09c4846ff7'


class ThinSpinner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_source=subprocess.check_output(['git','show','9e7f5af:deployment/nv_snapshot_quality.py'],cwd=ROOT).decode('utf8')
        node=next(n for n in ast.parse(cls.old_source).body if getattr(n,'name','')=='is_loading_frame')
        ns=dict(vars(quality));exec(compile(ast.Module(body=[node],type_ignores=[]),'before-thin-spinner','exec'),ns)
        cls.old=staticmethod(ns['is_loading_frame'])

    def setUp(self):
        guard=patch.object(socket.socket,'connect',side_effect=AssertionError('Network forbidden'))
        guard.start();self.addCleanup(guard.stop)

    def test_exact_original_has_a_thin_loading_arc_and_no_usable_dark_text(self):
        self.assertEqual(hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),META['original_image_sha256'])
        with Image.open(FIXTURE) as image:
            self.assertFalse(self.old(image,check_detail_panel=True))
            self.assertTrue(quality.is_loading_frame(image,check_detail_panel=True))
            self.assertTrue(quality.is_loading_frame(image,check_detail_panel=False))
            small=image.convert('RGB');small.thumbnail((768,768),Image.Resampling.BILINEAR)
            w,h=small.size;center=small.crop((int(w*.43),int(h*.39),int(w*.57),int(h*.61)))
            self.assertEqual(sum(b>120 and b-r>75 and b-g>45 for r,g,b in center.getdata()),1)
            self.assertEqual(sum(b>120 and b-r>65 and b-g>45 for r,g,b in center.getdata()),2)
        self.assertEqual(META['blue_center_pixels'],2)
        self.assertEqual(META['dark_pixels_below130'],0)

    def test_one_blue_pixel_or_a_blue_mark_outside_the_loader_region_is_not_enough(self):
        for positions in [[(255,200)],[(25,20),(26,20)]]:
            image=Image.new('RGB',(512,400),'white')
            for p in positions:image.putpixel(p,(20,90,240))
            self.assertFalse(quality.is_loading_frame(image))
        image.putpixel((255,200),(20,90,240));image.putpixel((256,200),(20,90,240))
        self.assertTrue(quality.is_loading_frame(image))
        real=painted(dict(name='Visible organization record'),'NV20191355156')
        real.putpixel((255,200),(20,90,240));real.putpixel((256,200),(20,90,240))
        self.assertFalse(quality.is_loading_frame(real,check_detail_panel=True))

    def test_original_populated_controls_still_pass(self):
        controls=json.loads((ROOT/'testing/fixtures/nv-painted-controls-20261215.json').read_bytes())
        controls+=json.loads((ROOT/'testing/fixtures/nv-thin-spinner-controls-20261215.json').read_bytes())
        self.assertEqual(len(controls),5)
        for c in controls:
            path=ROOT/'testing/fixtures'/c['image']
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),c['sha256'])
            with Image.open(path) as image:
                self.assertFalse(self.old(image,check_detail_panel=True))
                self.assertFalse(quality.is_loading_frame(image,check_detail_panel=True))

    def test_only_the_server_quality_predicate_changes_since_YT(self):
        before=ast.parse(self.old_source);after=ast.parse((ROOT/'deployment/nv_snapshot_quality.py').read_text(encoding='utf8'))
        original=next(n for n in before.body if getattr(n,'name','')=='is_loading_frame')
        for i,n in enumerate(after.body):
            if getattr(n,'name','')=='is_loading_frame':after.body[i]=original
        self.assertEqual(ast.dump(before),ast.dump(after))
        # NV-only collector rendering/pixel deltas are scoped independently by
        # test_nv_capture_rendering.cjs against the preserved installed baseline.
        for name in ['registry_snapshot_server.py','deployment/state_snapshots.py','deployment/post-run-recovery.js',
                     'deployment/staging_connector/registry-content.js','deployment/staging_connector/registry-worker.js',
                     'web-staging/optimized-workflows.js','deployment/performance_lab.py']:
            old=subprocess.check_output(['git','show','9e7f5af:'+name],cwd=ROOT).decode('utf8').replace('\r\n','\n')
            self.assertEqual((ROOT/name).read_text(encoding='utf8'),old,name)

    @unittest.skipUnless(os.getenv('CC_NV_ROSTER500'),'Recorded roster required')
    def test_500_distinct_publication_bindings_recover_once_without_changing_status(self):
        cases=json.loads(Path(os.environ['CC_NV_ROSTER500']).read_bytes())
        self.assertEqual(len(cases),500);self.assertEqual(len({c['ein'] for c in cases}),500)
        bad=base64.b64encode(FIXTURE.read_bytes()).decode();rows=[]
        with tempfile.TemporaryDirectory() as tmp,patch.object(snapshots,'STORE',snapshots.SQLiteStore(Path(tmp)/'archive.db')):
            for i,case in enumerate(cases):
                identifier='NV'+str(95000000+i);query=dict(state='NV',operation='detail',identifier=identifier)
                evidence={'fields':{'Entity Name':case['name'],'NV Business ID':identifier}}
                original=dict(state='NV',ein=case['ein'],matched_registry_name=case['name'],matched_registry_identifier=identifier,status='Revoked')
                record=dict(state='NV',ein=case['ein'],organization_name=case['name'],issued=time.time()-5,expires=time.time()+60,
                            completed=[dict(query=query,evidence=evidence)])
                image=dict(query=query,public_text=case['name']+' '+identifier,source_url=URL,captured_at=time.time(),image=bad)
                snapshots.connector_archive(record,dict(query_id='first',state_snapshot=image,evidence=evidence),query,evidence)
                self.assertEqual(record['nv_loading_frames'],[identifier]);self.assertFalse(record.get('source_snapshots'))
                packed={}
                def pack(value):packed.update(copy.deepcopy(value));return 'fixture-token'
                master=SimpleNamespace(ny_connector_pack=pack,final_four_clean_evidence=lambda v,q:v)
                followup=quality.prepare(master,record,selected=record['completed'][0],result=original)
                self.assertEqual(followup['query'],query);self.assertEqual(followup['nv_followup_ms'],14000)
                self.assertEqual(packed['nv_settled_result'],original)
                self.assertIsNone(quality.prepare(master,dict(record,expires=time.time()+2)))
                exhausted=copy.deepcopy(packed)
                payload=dict(query_id=followup['query_id'],state_snapshot=image,evidence=evidence)
                self.assertFalse(quality.finish(master,copy.deepcopy(packed),dict(payload,query_id='foreign'),'advance'))
                self.assertTrue(quality.finish(master,exhausted,payload,'advance'))
                self.assertFalse(exhausted.get('source_snapshots'));self.assertIsNone(quality.prepare(master,exhausted))
                payload['state_snapshot']={**image,'image':encoded(painted(case,identifier))}
                self.assertTrue(quality.finish(master,packed,payload,'advance'))
                linked=snapshots.attach_links(original,packed['source_snapshots'])
                self.assertEqual(linked['status'],original['status']);self.assertEqual(linked['matched_registry_identifier'],identifier)
                self.assertTrue(linked['evidence_url'].startswith('/state-snapshots/'))
                self.assertEqual(packed['completed'],record['completed'])
                rows.append(dict(name=case['name'],ein=case['ein'],thin_spinner_rejected=True,same_record_fresh_image_only=True,
                                 no_publication_after_exhausted_recovery=True,status_unchanged=True))
        proof=dict(passed=True,state='NV',distinct_organizations=500,controlled_publication_outcomes=1000,live_searches=0,
                   actual_original_image_sha256=META['original_image_sha256'],actual_healthy_control_images=5,
                   existing_recovery_allowance_ms=14000,collector_unchanged=True,rows=rows)
        if os.getenv('CC_NV_THIN_PROOF500'):Path(os.environ['CC_NV_THIN_PROOF500']).write_text(json.dumps(proof,indent=2))


if __name__=='__main__':unittest.main(verbosity=2)
