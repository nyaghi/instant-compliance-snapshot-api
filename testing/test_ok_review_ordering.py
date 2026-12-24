import json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as master
from deployment import ok_first_pass as ok,state_snapshots as ss
ROOT=Path(__file__).resolve().parents[1]

class OklahomaReviewOrdering(unittest.TestCase):
 def test_actual_source_candidates_use_shared_match_score_before_the_existing_three_card_limit(self):
  cases=json.loads((ROOT/'testing/fixtures/control-repairs-20261223/ok-review-ordering.json').read_bytes())
  with tempfile.TemporaryDirectory() as td,patch.object(master,'trial_identity',return_value={'permanent_staging':True}),patch.object(master,'NY_CONNECTOR_SIGNING_KEY','offline-local-ordering-control-'*3):
   store=ss.SQLiteStore(str(Path(td)/'source.sqlite'))
   for c in cases:
    with self.subTest(ein=c['organization']['ein']):
     original=c['before']['identity_review']['candidates']
     review=ok.FilingIdentityReview(c['before']['comments'])
     review.candidates=[(x['identifier'],x['name'],None) for x in original]
     row=ok.review_choices(master,c['public_scope'],c['outcome'],review,store=store)
     new=row['identity_review']['candidates']
     self.assertEqual({x['identifier'] for x in new},{x['identifier'] for x in original})
     self.assertFalse(row['success']);self.assertFalse(any(x['decision'] for x in new))
     signed=master.identity_review_unpack(row['identity_review']['token'],'','')
     self.assertEqual(len(signed['records']),len(original))
     rendered=subprocess.run(['node','testing/render_ok_review.cjs'],cwd=ROOT,input=json.dumps({'before':c['before'],'after':row}),capture_output=True,text=True,check=True)
     shown=json.loads(rendered.stdout)
     self.assertLessEqual(shown['after']['choiceCount'],3)
     self.assertTrue(shown['after']['fullSignedSetUnchanged'])
     expected=max(original,key=lambda x:master.score_candidate(c['public_scope']['name'],c['public_scope']['ein'],x)['score'])
     self.assertIn(expected['id'],shown['after']['visible'])
     if len(original)>3:self.assertNotIn(expected['id'],shown['before']['visible'])

if __name__=='__main__':unittest.main()
