"""One real scanned-header regression plus explicitly synthetic adverse controls."""
import copy,json,time,types,sys,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import registry_snapshot_server as c
FIX=Path(__file__).parent/'fixtures/hi-scanned-clipped-title'

class ClippedTitle(unittest.TestCase):
    def setUp(self):
        self.source=json.loads((FIX/'source.json').read_bytes())
        self.picture=Image.open(FIX/'header.png');self.addCleanup(self.picture.close)

    def read(self,*,ein=None,label=None,narrow=None,wide=None,rereads=None,expired=False):
        s=self.source;title_calls=[];field_calls=[];rereads=iter(s['field_rereads'] if rereads is None else rereads)
        def title(picture,**kwargs):
            title_calls.append(picture.size)
            return (s['title_narrow']if narrow is None else narrow,None)if len(title_calls)==1 else(s['title_full']if wide is None else wide,None)
        def fields(picture,**kwargs):
            field_calls.append((picture.size,kwargs))
            if kwargs.get('use_det')is False:return next(rereads),None
            return (s['legacy_fields']if picture.height==s['legacy_height']else s['full_fields']),None
        with patch.dict(sys.modules,{'rapidocr_onnxruntime':types.SimpleNamespace(RapidOCR=lambda **k:None)}),patch.object(c,'IRS_HEADER_TITLE_OCR',title),patch.object(c,'IRS_HEADER_OCR',fields):
            result=c.irs_scanned_header_period([(0,self.picture.copy())],ein or s['ein'],label or s['label'],s['source']['url'],time.monotonic()+(-1 if expired else 10),require_complete=True,legacy_heights={0:s['legacy_height']})
        return result,title_calls,field_calls

    def test_real_complete_title_triggers_one_header_reread_and_two_bounded_fields(self):
        result,titles,fields=self.read()
        self.assertEqual((result['period_begin'],result['period_end']),('2024-04-01','2025-03-31'))
        self.assertEqual(result['ein'],self.source['ein']);self.assertNotIn('period_assumed',result)
        self.assertEqual(len(titles),2);self.assertEqual(sum(k.get('use_det')is False for _,k in fields),2)
        self.assertTrue(all(height>=40 for (_,height),k in fields if k.get('use_det')is False))

    def test_form_number_remains_required_after_title_only_trigger(self):
        wide=[r for r in self.source['title_full']if '990'not in r[1]]
        with self.assertRaises(c.FilingPeriodReadIncomplete):self.read(wide=wide)

    def test_partial_and_low_confidence_titles_do_not_trigger_acceptance(self):
        for text,confidence in [('Return of Organization',.999),('ReturnofOrganizationExemptFromIncomeTax',.949)]:
            narrow=copy.deepcopy(self.source['title_narrow']);narrow[1][1:]=[text,confidence]
            with self.subTest(text=text,confidence=confidence),self.assertRaises(c.FilingPeriodReadIncomplete):self.read(narrow=narrow)

    def test_wrong_ein_wrong_year_untrusted_dates_and_expired_budget_stay_incomplete(self):
        for kwargs in [{'ein':'999999999'},{'label':2023},{'rereads':[[['APR 1,2024',.949]]]},{'expired':True}]:
            with self.subTest(kwargs=kwargs),self.assertRaises(c.FilingPeriodReadIncomplete):self.read(**kwargs)

if __name__=='__main__':unittest.main()
