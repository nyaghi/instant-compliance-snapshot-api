"""One real period-collision regression; synthetic controls add no organizations."""
import hashlib,json,sys,unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import registry_snapshot_server as cc

class AsOf(date):
    @classmethod
    def today(cls):return cls(2026,12,29)

class SameYearExtension(unittest.TestCase):
    def setUp(self):
        self.fixture=json.loads((Path(__file__).parent/'fixtures/nm-same-year-extension-20261229/reported.json').read_text('utf8'))
        self.module=cc.load_wa_nm_module()
        for owner in (cc,self.module):
            p=patch.object(owner,'date',AsOf);p.start();self.addCleanup(p.stop)
    def classify(self,rows=None):
        e=self.fixture['evidence']; rows=rows if rows is not None else e['history_rows']
        r=self.module.SearchResult(e['name'],e['ein'],'NM',self.module.STATUS_UNKNOWN,'',self.fixture['source_url'],'')
        r.matched_registry_name=e['name'];r.matched_registry_identifier=e['ein']
        with patch.object(self.module,'nm_extract_fye',side_effect=AssertionError('Offline only')):
            return cc.nm_apply_status_history_master(self.module,r,[(int(y),d,t) for y,d,t in rows if str(y).isdigit()],'6/30/2025')
    def test_real_later_same_label_extension_does_not_reuse_the_old_deadline(self):
        r=self.classify()
        self.assertEqual(r.status,self.module.STATUS_UNKNOWN)
        self.assertFalse(r.success)
        self.assertNotIn('Due:',r.raw_status_text)
        self.assertIn('same tax-year label',r.source_note)
        self.assertIn('no filing deadline',r.source_note)
    def test_real_original_image_and_period_remain_bound(self):
        p=Path(__file__).parent/'fixtures/nm-same-year-extension-20261229/reported-detail.jpg'
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),self.fixture['image_sha256'])
        self.assertEqual(self.fixture['evidence']['financial_periods'][0]['period_end'],'6/30/2025')
        self.assertIn(['2025','Extension Granted','9/15/2026'],self.fixture['evidence']['history_rows'])
    def test_row_order_does_not_change_the_real_outcome(self):
        a=self.classify();b=self.classify(list(reversed(self.fixture['evidence']['history_rows'])))
        self.assertEqual((a.status,a.raw_status_text,a.source_note),(b.status,b.raw_status_text,b.source_note))
    def test_public_comment_preserves_period_uncertainty(self):
        r=self.classify();e=self.fixture['evidence'];o=cc.checker.Organization(e['name'],e['ein'])
        copied=cc.copy_external_result(o,'NM',r);text=cc.comments_for_result(copied,'',copied.status)
        self.assertNotIn(cc.public_status(copied),{'Current','Delinquent','Not Registered','Upcoming Filing'})
        self.assertIn('same tax-year label',text)
        self.assertNotIn('Due: 06/30/2026',text)
    def test_supplemental_later_explicit_delinquency_still_controls(self):
        rows=self.fixture['evidence']['history_rows']+[['2025','Registration Submission Delinquent','12/28/2026']]
        self.assertEqual(self.classify(rows).status,'Delinquent')
    def test_bound_identity_survives_uncertainty_but_not_a_foreign_ein(self):
        e=self.fixture['evidence'];o=cc.checker.Organization(e['name'],e['ein'])
        r=cc.copy_external_result(o,'NM',self.classify())
        r._cc_selected_source_identity=('NM',r.matched_registry_name,r.matched_registry_identifier,r.source_url)
        self.assertTrue(cc.preserves_selected_source_identity(r))
        cc.normalize_registry_match_fields(r,o)
        self.assertEqual(cc.canonical_ein_digits(r.matched_registry_identifier),e['ein'])
        r.matched_registry_identifier='12-3456789'
        r._cc_selected_source_identity=('NM',r.matched_registry_name,r.matched_registry_identifier,r.source_url)
        self.assertFalse(cc.preserves_selected_source_identity(r))

if __name__=='__main__':unittest.main(verbosity=2)
