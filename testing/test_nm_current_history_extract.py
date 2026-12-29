"""Real reported capture plus explicitly supplemental guard/boundary controls."""
import base64,copy,hashlib,io,json,unittest
from pathlib import Path
from pypdf import PdfReader,PdfWriter
from reportlab.pdfgen import canvas
from deployment import state_snapshots as ss,nm_status_history_extract as history

FIXTURE=Path(__file__).parent/'fixtures/nm-current-history-20261229'

class NMCurrentHistory(unittest.TestCase):
    def setUp(self):
        self.fixture=json.loads((FIXTURE/'reported.json').read_text('utf8'))
        self.query=self.fixture['query'];self.evidence=self.fixture['evidence']
        self.image=(FIXTURE/'reported-detail.jpg').read_bytes()
        self.assertEqual(hashlib.sha256(self.image).hexdigest(),self.fixture['image_sha256'])
        self.record=dict(state='NM',ein='13-5613797',organization_name='American Heart Association Inc.')
        self.asset=dict(kind='image',state='NM',ein=self.record['ein'],run_id='nm_current_history_unit',
            source_url=self.fixture['source_url'],captured_at=self.fixture['captured_at'],
            content=base64.b64encode(self.image).decode(),identifier='135613797',
            record_name=self.evidence['name'],organization_name=self.record['organization_name'],
            public_text=self.fixture['public_text'],operation='detail')
    def bind(self):return history.bind(self.asset,self.record,self.query,self.evidence)
    def test_real_current_extension_is_readable_without_changing_original_pixels(self):
        original=ss.render_pdf({'kind':'image'},self.image)
        self.assertNotIn('12/22/2026',PdfReader(io.BytesIO(original)).pages[0].extract_text() or '')
        self.asset['nm_status_history_extract']=self.bind();self.assertIsNotNone(self.bind())
        meta,raw=ss.validate_asset(self.asset,ein='135613797',state='NM',run_id=self.asset['run_id'])
        pdf=ss.render_pdf(meta,raw);pages=PdfReader(io.BytesIO(pdf)).pages
        self.assertEqual(len(pages),1)
        text=pages[0].extract_text();self.assertIn('not a screenshot',text)
        self.assertIn('Extension Granted',text);self.assertIn('12/22/2026',text)
        for row in self.evidence['history_rows']:
            self.assertIn(''.join(' '.join(row).split()),''.join(text.split()))
        self.assertEqual(pages[0].images[0].indirect_reference.get_object().get_data(),self.image)
    def test_display_and_canonical_eins_bind_to_the_same_record(self):
        self.assertIsNotNone(self.bind())
        self.asset['ein']='135613797';self.record['ein']='135613797'
        self.assertIsNotNone(self.bind())
    def test_incomplete_or_different_query_is_not_attached(self):
        self.evidence['complete']=False;self.assertIsNone(self.bind())
        self.evidence['complete']=True
        self.evidence['query']={**self.query,'identifier':'123456789'}
        self.assertIsNone(self.bind())
    def test_rows_and_identity_must_be_present_in_the_original_source(self):
        original=copy.deepcopy(self.evidence)
        self.evidence['history_rows'][0][2]='1/1/2099';self.assertIsNone(self.bind())
        self.evidence=original;self.asset['public_text']='A home page without the selected source record'
        self.assertIsNone(self.bind())
    def test_foreign_ein_url_name_or_state_is_rejected(self):
        value=self.bind()
        for field,replacement in [('ein','123456789'),('name','Unrelated Entity'),
                ('source_url','https://secure.nmdoj.gov/CharitySearch/CharityDetail.aspx?FEIN=12-3456789')]:
            bad={**value,field:replacement}
            with self.subTest(field=field),self.assertRaises(ValueError):history.validate(bad,self.asset)
        with self.assertRaises(ValueError):history.validate(value,{**self.asset,'state':'CA'})
    def test_no_history_keeps_the_original_path(self):
        self.evidence['history_rows']=[];self.assertIsNone(self.bind())
    def test_supplemental_hundred_page_boundary_preserves_every_page(self):
        # Generated pages are boundary controls, never additional organizations.
        original=PdfReader(io.BytesIO(ss.render_pdf({'kind':'image'},self.image)))
        extra=io.BytesIO();c=canvas.Canvas(extra)
        for i in range(99):c.drawString(40,700,'Supplemental PDF boundary page '+str(i+1));c.showPage()
        c.save();writer=PdfWriter();writer.add_page(original.pages[0])
        for page in PdfReader(io.BytesIO(extra.getvalue())).pages:writer.add_page(page)
        data=io.BytesIO();writer.write(data);raw=data.getvalue()
        asset={**self.asset,'kind':'source_pdf','operation':'detail_registration',
               'content':base64.b64encode(raw).decode(),'nm_status_history_extract':self.bind()}
        meta,source=ss.validate_asset(asset,ein='135613797',state='NM',run_id=asset['run_id'])
        result=PdfReader(io.BytesIO(ss.render_pdf(meta,source)))
        self.assertEqual(len(result.pages),100)
        self.assertEqual(result.pages[-1].extract_text().strip(),'Supplemental PDF boundary page 99')
        self.assertEqual(result.pages[0].images[0].indirect_reference.get_object().get_data(),self.image)
    def test_other_original_pdf_bytes_are_returned_unchanged(self):
        data=b'unchanged-original-pdf-control'
        self.assertIs(ss.render_pdf({'kind':'source_pdf'},data),data)
    def test_real_long_names_and_history_variants_preserve_every_source_row(self):
        for file in sorted(FIXTURE.glob('[0-9]*.json')):
            fixture=json.loads(file.read_text('utf8'));evidence=fixture['evidence']
            with self.subTest(ein=evidence['ein']):
                image=(FIXTURE/(file.stem+'.jpg')).read_bytes()
                self.assertEqual(hashlib.sha256(image).hexdigest(),fixture['image_sha256'])
                record={**self.record,'ein':evidence['ein'],'organization_name':evidence['name']}
                asset={**self.asset,'ein':evidence['ein'],'identifier':evidence['ein'],
                    'record_name':evidence['name'],'source_url':fixture['source_url'],
                    'public_text':fixture['public_text'],'content':base64.b64encode(image).decode()}
                asset['nm_status_history_extract']=history.bind(asset,record,fixture['query'],evidence)
                self.assertIsNotNone(asset['nm_status_history_extract'])
                meta,raw=ss.validate_asset(asset,ein=evidence['ein'],state='NM',run_id=asset['run_id'])
                page=PdfReader(io.BytesIO(ss.render_pdf(meta,raw))).pages[0]
                text=''.join(page.extract_text().split())
                for row in evidence['history_rows']:self.assertIn(''.join(' '.join(row).split()),text)
                self.assertEqual(page.images[0].indirect_reference.get_object().get_data(),image)

if __name__=='__main__':unittest.main()
