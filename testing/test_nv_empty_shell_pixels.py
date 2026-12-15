"""Reject the exact published empty shell while preserving bounded recapture."""
import ast,base64,hashlib,io,json,os,subprocess,tempfile,time,types,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image,ImageDraw
from deployment import nv_snapshot_quality as quality,state_snapshots as snapshots

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'testing/fixtures/nv-empty-shell-20261215.jpeg'
META=json.loads(FIXTURE.with_suffix('.json').read_bytes())
URL='https://orion.nv.gov/portal/public/#/public/nvsos/en/CaseXscreen?screen=Manage-Business&id=40657bad-c090-4307-82e8-d23921cababc'

def painted(case,identifier,background='white',sparse=False):
    im=Image.new('RGB',(512,400),background);draw=ImageDraw.Draw(im)
    draw.text((30,20),'Nevada public detail',fill='black')
    draw.text((30,100),case['name'][:65],fill='black')
    if not sparse:
        draw.text((30,140),'NV Business ID: '+identifier,fill='black')
        draw.text((30,170),'Status: Revoked',fill='black')
        draw.text((30,200),'Annual renewal due: 10/31/2025',fill='black')
    return im

def encoded(im):
    out=io.BytesIO();im.save(out,format='JPEG',quality=90);return base64.b64encode(out.getvalue()).decode()

class EmptyShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','3eb5970:deployment/nv_snapshot_quality.py'],cwd=ROOT).decode('utf8')
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='is_loading_frame')
        ns=dict(quality.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'before-nv','exec'),ns)
        cls.old=staticmethod(types.FunctionType(ns['is_loading_frame'].__code__,quality.__dict__))
        cls.old.__kwdefaults__={'check_detail_panel':False}

    def test_actual_published_empty_shell_rejected_with_original_bytes_retained(self):
        self.assertEqual(hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),META['sha256'])
        with Image.open(FIXTURE) as im:
            self.assertEqual(list(im.size),META['source_dimensions'])
            self.assertFalse(self.old(im,check_detail_panel=True))
            self.assertTrue(quality.is_loading_frame(im,check_detail_panel=True))

    def test_header_and_footer_do_not_establish_record_content(self):
        for color in ['white',(233,241,244),(245,245,245),(220,230,240)]:
            im=Image.new('RGB',(512,400),color);draw=ImageDraw.Draw(im)
            draw.text((20,20),'Nevada public portal',fill='black')
            draw.text((20,385),'Copyright Nevada',fill='black')
            self.assertTrue(quality.is_loading_frame(im,check_detail_panel=True))
            self.assertFalse(quality.is_loading_frame(im,check_detail_panel=False))

    def test_sparse_and_dense_painted_record_panels_are_not_empty_shells(self):
        case={'name':'Tread Lightly, Inc.'}
        for color in ['white',(233,241,244),(245,245,245)]:
            for sparse in [False,True]:
                self.assertFalse(quality.is_loading_frame(painted(case,'NV20161606499',color,sparse),check_detail_panel=True))
        for control in json.loads((ROOT/'testing/fixtures/nv-painted-controls-20261215.json').read_bytes()):
            path=ROOT/'testing/fixtures'/control['image']
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),control['sha256'])
            with Image.open(path) as im:
                self.assertFalse(quality.is_loading_frame(im,check_detail_panel=True))
                self.assertFalse(self.old(im,check_detail_panel=True))

    def test_existing_blue_spinner_rejection_still_applies(self):
        im=Image.new('RGB',(512,400),'white');draw=ImageDraw.Draw(im)
        draw.text((50,40),'Nevada public detail',fill='silver');draw.ellipse((242,186,270,214),outline='blue',width=4)
        self.assertTrue(quality.is_loading_frame(im,check_detail_panel=True))

    def test_capture_and_master_logic_are_unchanged(self):
        for name in ['registry_snapshot_server.py','deployment/staging_connector/state-snapshot-worker.js',
                     'deployment/staging_connector/registry-content.js','deployment/staging_connector/registry-worker.js']:
            old=subprocess.check_output(['git','show','3eb5970:'+name],cwd=ROOT).decode('utf8').replace('\r\n','\n')
            self.assertEqual((ROOT/name).read_text(encoding='utf8').replace('\r\n','\n'),old)
        old=ast.parse(subprocess.check_output(['git','show','3eb5970:deployment/nv_snapshot_quality.py'],cwd=ROOT).decode('utf8'))
        new=ast.parse((ROOT/'deployment/nv_snapshot_quality.py').read_text(encoding='utf8'))
        prior=next(n for n in old.body if getattr(n,'name','')=='is_loading_frame')
        for i,n in enumerate(new.body):
            if getattr(n,'name','')=='is_loading_frame':new.body[i]=prior
        self.assertEqual(ast.dump(old),ast.dump(new))

    @unittest.skipUnless(os.getenv('CC_NV_ROSTER500'),'Recorded roster required')
    def test_500_distinct_NV_records_only_painted_bound_recapture_can_publish(self):
        cases=json.loads(Path(os.environ['CC_NV_ROSTER500']).read_bytes())
        self.assertEqual(len(cases),500);self.assertEqual(len({c['ein'] for c in cases}),500)
        bad=base64.b64encode(FIXTURE.read_bytes()).decode();rows=[]
        with tempfile.TemporaryDirectory() as tmp,patch.object(snapshots,'STORE',snapshots.SQLiteStore(Path(tmp)/'source.db')):
            for i,case in enumerate(cases):
                identifier='NV'+str(90000000+i);query=dict(state='NV',operation='detail',identifier=identifier)
                evidence={'fields':{'Entity Name':case['name'],'NV Business ID':identifier}}
                original=dict(state='NV',ein=case['ein'],matched_registry_name=case['name'],matched_registry_identifier=identifier,status='Revoked')
                record=dict(state='NV',ein=case['ein'],organization_name=case['name'],issued=time.time()-5,expires=time.time()+60,
                            completed=[dict(query=query,evidence=evidence)])
                snapshot=dict(query=query,public_text=case['name']+' '+identifier,source_url=URL,captured_at=time.time(),image=bad)
                payload=dict(query_id='first',state_snapshot=snapshot,evidence=evidence)
                snapshots.connector_archive(record,payload,query,evidence)
                self.assertEqual(record['nv_loading_frames'],[identifier]);self.assertFalse(record.get('source_snapshots'))
                packed={}
                def pack(value):packed.update(value);return 'fixture-token'
                master=SimpleNamespace(ny_connector_pack=pack,final_four_clean_evidence=lambda value,q:value)
                followup=quality.prepare(master,record,selected=record['completed'][0],result=original)
                self.assertEqual(followup['query'],query);self.assertEqual(followup['nv_followup_ms'],14000)
                self.assertEqual(packed['nv_settled_result'],original)
                self.assertIsNone(quality.prepare(master,dict(record,expires=time.time()+2)))
                self.assertIsNone(quality.prepare(master,packed))
                wrong={**payload,'query_id':'foreign'};self.assertFalse(quality.finish(master,dict(packed),wrong,'advance'))
                payload['query_id']=followup['query_id'];snapshot['image']=encoded(painted(case,identifier))
                self.assertTrue(quality.finish(master,packed,payload,'advance'))
                linked=snapshots.attach_links(original,packed['source_snapshots'])
                self.assertEqual(linked['status'],'Revoked');self.assertEqual(linked['matched_registry_identifier'],identifier)
                self.assertTrue(linked['evidence_url'].startswith('/state-snapshots/'))
                self.assertEqual(packed['completed'],record['completed'])
                rows.append(dict(name=case['name'],ein=case['ein'],bad_pixels_rejected=True,painted_same_record_only=True,status_unchanged=True))
        if os.getenv('CC_NV_PIXEL_PROOF500'):
            Path(os.environ['CC_NV_PIXEL_PROOF500']).write_text(json.dumps(dict(passed=True,state='NV',distinct_organizations=500,
              live_searches=0,actual_bad_image_sha256=META['sha256'],controlled_publication_records=500,rows=rows),indent=2))

if __name__=='__main__':unittest.main(verbosity=2)
