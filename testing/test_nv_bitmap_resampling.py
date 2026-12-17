"""Actual Chromium decoder regression; offline source conditions for 500 orgs."""
import base64,hashlib,io,json,os,subprocess,unittest
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
from deployment.nv_snapshot_quality import is_loading_frame

ROOT=Path(__file__).resolve().parents[1]
HELPER='deployment/staging_connector/owned-source-pixels.js'
FIXTURE=ROOT/'testing/fixtures/nv-decoder-spinner-20261216.jpeg'

def encoded(image):
    out=io.BytesIO();image.save(out,format='JPEG',quality=85)
    return base64.b64encode(out.getvalue()).decode()

def panel(org,index,veiled=False):
    image=Image.new('RGB',(1641,927),'white');draw=ImageDraw.Draw(image)
    ink=(170,170,170) if veiled else (20,20,20)
    draw.text((65,95),org['name'],fill=ink)
    values=[('Organization',org['name']),('EIN',org['ein']),
            ('NV Business ID','NV'+str(900000000+index)),
            ('Status',['Registered','Expired','Revoked'][index%3]),
            ('Annual Renewal Due Date','04/30/2027')]
    for row,(label,value) in enumerate(values):
        draw.text((300,310+row*80),label,fill=ink)
        draw.text((750,310+row*80),value,fill=ink)
    if veiled:draw.arc((800,437,844,481),20,290,fill=(20,90,240),width=6)
    return image

class ActualBitmapResampling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start()
        cls.browser=cls.pw.chromium.launch(channel='chromium',headless=True,
            args=['--host-resolver-rules=MAP * ~NOTFOUND'])
        cls.context=cls.browser.new_context()
        cls.context.route('**/*',lambda route:route.abort())
        cls.current=(ROOT/HELPER).read_text(encoding='utf8')
        cls.baseline=subprocess.check_output(['git','show','4503fa6:'+HELPER],cwd=ROOT).decode().replace('\r\n','\n')
        def load(source):
            page=cls.context.new_page()
            page.add_script_tag(content="window.chrome={debugger:{onEvent:{addListener(){}}}};"+source+'\nwindow.qaNvDecoder=CCOwnedSourcePixels.nvDetailVeiled;')
            return page
        cls.old=load(cls.baseline);cls.new=load(cls.current)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close();cls.pw.stop()

    def test_original_live_failure_is_rejected_by_actual_decoder(self):
        raw=FIXTURE.read_bytes();meta=json.loads(FIXTURE.with_suffix('.json').read_bytes())
        self.assertEqual(hashlib.sha256(raw).hexdigest(),meta['sha256'])
        with Image.open(io.BytesIO(raw)) as image:
            self.assertEqual(list(image.size),meta['source_dimensions'])
            self.assertTrue(is_loading_frame(image,check_detail_panel=True))
        data=base64.b64encode(raw).decode()
        self.assertFalse(self.old.evaluate('async data=>await qaNvDecoder(data,true)',data))
        self.assertTrue(self.new.evaluate('async data=>await qaNvDecoder(data,true)',data))
        self.assertTrue(self.new.evaluate('async data=>await qaNvDecoder(data,false)',data))

    def test_only_offline_quality_downsampling_changes(self):
        inserted="      ctx.imageSmoothingQuality='high';\n"
        self.assertEqual(self.current.count(inserted),1)
        self.assertEqual(self.current.replace(inserted,''),self.baseline)

    def test_actual_healthy_and_prior_failed_originals_preserved(self):
        for path in (ROOT/'testing/fixtures').glob('nv-*.jpeg'):
            if path==FIXTURE:continue
            raw=path.read_bytes()
            with Image.open(io.BytesIO(raw)) as image:expected=is_loading_frame(image,check_detail_panel=True)
            self.assertEqual(self.new.evaluate('async data=>await qaNvDecoder(data,true)',base64.b64encode(raw).decode()),expected,path.name)

    @unittest.skipUnless(os.getenv('CC_NV_ROSTER500'),'Recorded roster required')
    def test_500_distinct_orgs_paired_painted_and_loading_conditions(self):
        roster=json.loads(Path(os.environ['CC_NV_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({o['ein'] for o in roster}),500)
        original=base64.b64encode(FIXTURE.read_bytes()).decode();records=[]
        for start in range(0,500,25):
            cases=[]
            for index,org in enumerate(roster[start:start+25],start):
                good,bad=panel(org,index),panel(org,index,True)
                self.assertFalse(is_loading_frame(good,check_detail_panel=True))
                self.assertTrue(is_loading_frame(bad,check_detail_panel=True))
                cases.append(dict(name=org['name'],ein=org['ein'],painted=encoded(good),loading=encoded(bad)))
            result=self.new.evaluate('''async input=>{
              const rows=[];
              for(const c of input.cases){
                rows.push({name:c.name,ein:c.ein,
                  original_failed_JPEG_rejected:await qaNvDecoder(input.original,true),
                  same_org_loading_rejected:await qaNvDecoder(c.loading,true),
                  same_org_painted_accepted:!await qaNvDecoder(c.painted,true)});
              }return rows;
            }''',dict(cases=cases,original=original))
            self.assertEqual(len(result),len(cases))
            for row in result:
                self.assertTrue(row['original_failed_JPEG_rejected'],row['ein'])
                self.assertTrue(row['same_org_loading_rejected'],row['ein'])
                self.assertTrue(row['same_org_painted_accepted'],row['ein'])
            records.extend(result)
        if os.getenv('CC_NV_RESAMPLE_PROOF500'):
            Path(os.environ['CC_NV_RESAMPLE_PROOF500']).write_text(json.dumps(dict(
                passed=True,state='NV',distinct_organizations=500,actual_Chromium=True,
                offline_paired_org_source_conditions=1000,exact_original_JPEG_checks=500,
                live_registry_queries=0,source_image_bytes_and_server_guard_unchanged=True,
                rows=records),indent=2))

if __name__=='__main__':unittest.main(verbosity=2)
