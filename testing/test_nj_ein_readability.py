"""Real source clipping regression; injected rejection controls count as no orgs."""
import ast, copy, hashlib, json, subprocess, time, unittest
from pathlib import Path
from deployment import source_visual_adapters as a
from testing import test_nj_selected_evidence_handoff as handoff

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / 'testing/fixtures/nj-ein-readability-20261226'

class Readability(unittest.TestCase):
    def setUp(self):
        self.original = json.loads((FIX/'observed-field-fit.json').read_text(encoding='utf8'))
        self.native = json.loads((FIX/'readable-capture.json').read_text(encoding='utf8'))
        self.h = handoff.SelectedEvidenceHandoff(); self.h.setUp()
        h = self.h; f = self.native['fields']; url = self.native['source_url']
        h.result.update(ein=f['ein'], organization_name=f['name'], matched_registry_name=f['name'], verified_registry_ein=f['ein'])
        h.run.ein=f['ein']; h.run.source_detail_hints={f['ein']:{'name':f['name'],'url':url,
            'source_schema':'crsm_charitypublic','public_record_id':url.split('id=')[1].split('&')[0],
            'registration':f['credential'],'raw_status':f['status']}}
        h.page.url=url
        h.fields={'name':f['name'],'crsm_federalein':f['ein'],'accountnumber':f['credential'],
            'crsm_filestanding':f['status'],'crsm_fiscalyearenddate_datepicker_description':'',
            '_source_schema':'crsm_charitypublic','_source_record_id':url.split('id=')[1].split('&')[0]}
        h.page.inner_text.return_value='\n'.join(h.fields.values())
        h.page.screenshot.return_value=(FIX/'readable-native.jpg').read_bytes()
        self.reads=[]
        self.fit=copy.deepcopy(self.native['readability'])
        self.after_fit=copy.deepcopy(self.fit)
        def evaluate(js,*args):
            if js==a.NJ_VISIBLE_FIELDS:return copy.deepcopy(h.fields)
            if js==a.NJ_PREPARE_READABLE_FIELDS:
                self.reads.append(args)
                return copy.deepcopy(self.after_fit if args else self.fit)
            return f['geometry']
        h.page.evaluate.side_effect=evaluate

    def test_real_source_clipping_was_missed_by_prior_capture(self):
        self.assertGreater(self.original['observed']['before']['scrollWidth'],self.original['observed']['before']['clientWidth'])
        source=subprocess.check_output(['git','show','da64a12f45902f8d6f54710b3848cb45da5ebb25:deployment/source_visual_adapters.py'],cwd=ROOT).decode('utf8')
        function=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef) and n.name=='capture_selected_nj_source')
        scope=dict(vars(a));exec(compile(ast.Module(body=[function],type_ignores=[]),'<prior-ABW-capture>','exec'),scope)
        self.fit['einFits']=False
        scope['capture_selected_nj_source'](self.h.master,self.h.result,self.h.run,time.monotonic()+30)
        self.assertEqual(len(self.h.run.documents),1)
        self.assertEqual(self.reads,[])

    def test_readable_original_values_are_archived_unchanged(self):
        for f in json.loads((FIX/'manifest.json').read_text(encoding='utf8'))['readable_files']:
            self.assertEqual(hashlib.sha256((FIX/f['file']).read_bytes()).hexdigest(),f['sha256'])
        self.h.capture()
        self.assertEqual(self.h.run.visual_adapter_facts[-1]['outcome'],'captured')
        self.assertEqual(self.h.run.documents[0][1],(FIX/'readable-native.jpg').read_bytes())
        self.assertEqual(self.reads,[(),({'prepare':False},)])

    def test_clipped_or_changed_values_cannot_be_archived(self):
        # Supplemental injected guard variations, not additional source cases.
        for key in ['einFits','nameFits','credentialFits','valueUnchanged']:
            with self.subTest(key=key):
                self.setUp();self.fit[key]=False;self.h.capture()
                self.assertEqual(self.h.run.documents,[])
                self.h.page.screenshot.assert_not_called()
                self.assertEqual(self.h.run.visual_adapter_facts[-1]['outcome'],'critical_field_text_clipped')

    def test_post_photo_clipping_is_rejected_without_changing_the_photo(self):
        self.after_fit['einFits']=False;self.h.capture()
        self.h.page.screenshot.assert_called_once()
        self.assertEqual(self.h.run.documents,[])
        self.assertEqual(self.h.run.visual_adapter_facts[-1]['outcome'],'critical_field_text_clipped_after_capture')
        self.assertEqual(self.reads[-1],({'prepare':False},))

if __name__=='__main__':unittest.main()
