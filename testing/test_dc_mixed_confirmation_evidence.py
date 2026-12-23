"""Three independently captured organizations; original license images retained."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import tempfile
import time
import types
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import dc_boss_discovery as candidate
from deployment import state_snapshots as snapshots

ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(__file__).parent/'fixtures/dc-mixed-confirmation-evidence-20261222'
FIXTURE=json.loads((SOURCE/'source.json').read_bytes())
OWNER=['local-replay@example.test','local-source-replay']


class MixedConfirmationEvidence(unittest.TestCase):
    def setUp(self):
        for target,name,value in [(socket.socket,'connect',OSError('Offline source replay'))]:
            control=patch.object(target,name,side_effect=value);control.start();self.addCleanup(control.stop)
        for name,value in [('trial_identity',{'origin':'local','email':OWNER[0],'device':OWNER[1]}),
                           ('NY_CONNECTOR_SIGNING_KEY','local-replay-only-key-not-used-in-any-deployment'*2)]:
            control=patch.object(master,name,return_value=value) if name=='trial_identity' else patch.object(master,name,value)
            control.start();self.addCleanup(control.stop)
        control=patch.dict(master.PUBLIC_PROFILE_CACHE,{
            FIXTURE['organization']['ein']:{'organization':copy.deepcopy(FIXTURE['ein_profile']['organization'])}})
        control.start();self.addCleanup(control.stop)

    def run_source(self,module):
        org=FIXTURE['organization']
        started=module.start(master,dict(organization_name=org['name'],ein=org['ein'],alternate_names=org['aliases']),OWNER)
        scope=master.identity_review_unpack(started['token'],*OWNER)
        self.assertEqual(scope['terms'],[query['term'] for query in FIXTURE['searches']])
        now=time.time();receipts=[]
        keys={'licenseId','licenseNumber','licenseeName','licenseActivity','licenseMultipleActivties','effectiveDate','licenseEndDate','licenseeAddress'}
        address={'streetAddress1','streetAddress2','city','state','zip5','country','fullAddress'}
        for query in FIXTURE['searches']:
            rows=[]
            for source in query['body']['data']['licensingResults']:
                row={k:copy.deepcopy(source[k]) for k in keys}
                row['licenseeAddress']={k:row['licenseeAddress'].get(k) for k in address}
                rows.append(row)
            receipts.append(dict(term=query['term'],url=module.SEARCH,search_type='Business Name',comparison='Contains',
                http_status=200,complete=True,count=len(rows),rows=rows,submitted_at=now-.01,completed_at=now))
        prepared=module.prepare_details(master,scope,dict(ok=True,request=started['request'],receipts=receipts))
        self.assertEqual(prepared['phase'],'inspect')
        inspected=master.identity_review_unpack(prepared['token'],*OWNER)
        request=module.inspection_requests(inspected)[0]
        originals={row['identifier']:row for row in FIXTURE['details']}
        details=[dict(url=originals[t['identifier']]['source_url'],
                      public_text=originals[t['identifier']]['public_text'],observed_at=time.time()) for t in request['targets']]
        finished=module.finish_inspection(master,inspected,dict(ok=True,request=request,details=details))
        self.assertEqual(finished['phase'],'capture')
        captured=master.identity_review_unpack(finished['token'],*OWNER)
        with tempfile.TemporaryDirectory() as folder:
            store=snapshots.SQLiteStore(str(Path(folder)/'local.db'))
            store_token=snapshots.STORE_OVERRIDE.set(store)
            try:
                completions=[]
                for req in finished['requests']:
                    original=originals[req['identifier']];image=(SOURCE/original['image']).read_bytes()
                    self.assertEqual(hashlib.sha256(image).hexdigest(),original['image_sha256'])
                    target=next(r for r in inspected['targets'] if r['licenseNumber']==req['identifier'])
                    completions.append(dict(ok=True,request=req,url=original['source_url'],public_text=original['public_text'],
                        source_fields=module.detail_fields(target,dict(url=original['source_url'],public_text=original['public_text'])),
                        captured_at=time.time(),image=base64.b64encode(image).decode()))
                result=module.capture(master,captured,completions,store=store)
                cards=result['identity_review']['candidates']
                self.assertEqual([c['identifier'] for c in cards],FIXTURE.get('expected_choices',['69004892']))
                rejected=master.resolve_identity_review(dict(token=result['identity_review']['token'],ein=result['ein'],state='DC',
                    candidate_id=cards[0]['id'],action='reject'),*OWNER)
                selected=FIXTURE.get('expected_selected','53004418')
                self.assertEqual(rejected['status'],FIXTURE.get('expected_status','Closed / Withdrawn / Canceled'))
                self.assertEqual(rejected['matched_registry_identifier'],selected)
                if rejected.get('evidence_url'):
                    ident=rejected['evidence_url'].split('/')[-1].split('.')[0]
                    metadata,pdf=snapshots.saved_pdf(ident,store)
                    self.assertEqual(metadata['identifier'],selected)
                    self.assertEqual(metadata['source_sha256'],originals[selected]['image_sha256'])
                    self.assertTrue(pdf.startswith(b'%PDF'))
                return dict(requested=[r['identifier'] for r in finished['requests']],
                            selected_image=bool(rejected.get('evidence_url')),status=rejected['status'])
            finally:snapshots.STORE_OVERRIDE.reset(store_token)

    def test_prior_build_reproduces_the_missing_confirmed_record_image(self):
        previous=types.ModuleType('deployed_dc_discovery')
        code=subprocess.check_output(['git','show','192e52d2a2bf841f420669fac3c6b32369c0fe4e:deployment/dc_boss_discovery.py'],cwd=ROOT)
        exec(compile(code,'deployed_dc_discovery.py','exec'),previous.__dict__)
        observed=self.run_source(previous)
        self.assertEqual(observed['requested'],['69004892'])
        self.assertFalse(observed['selected_image'])

    def test_candidate_preserves_both_original_images_through_signed_rejection(self):
        observed=self.run_source(candidate)
        self.assertEqual(set(observed['requested']),{'69004892','53004418'})
        self.assertTrue(observed['selected_image'])

    def test_two_additional_real_source_families_fail_before_and_retain_originals_after(self):
        previous=types.ModuleType('deployed_dc_discovery')
        code=subprocess.check_output(['git','show','192e52d2a2bf841f420669fac3c6b32369c0fe4e:deployment/dc_boss_discovery.py'],cwd=ROOT)
        exec(compile(code,'deployed_dc_discovery.py','exec'),previous.__dict__)
        for ein in ['472747112','264035461']:
            folder=Path(__file__).parent/'fixtures/dc-mixed-confirmation-evidence-20261223'/ein
            fixture=json.loads((folder/'source.json').read_bytes())
            with self.subTest(ein=ein),patch.dict(globals(),FIXTURE=fixture,SOURCE=folder),patch.dict(master.PUBLIC_PROFILE_CACHE,{ein:{'organization':fixture['ein_profile']['organization']}}):
                before=self.run_source(previous)
                self.assertFalse(before['selected_image'])
                after=self.run_source(candidate)
                self.assertTrue(after['selected_image'])
                self.assertEqual(set(after['requested']),{row['identifier'] for row in fixture['details']})


if __name__=='__main__':unittest.main()
