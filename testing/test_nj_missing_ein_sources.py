"""Real portal records with missing identifiers; external-identity controls separate."""
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import state_snapshots as snapshots
from deployment import nj_unnumbered_review as unnumbered
from deployment.completed_response_history import nj_rows
from testing.replay_nj_source_cohort import archive_original, CapturedGridPage

FIX=Path(__file__).parent/'fixtures/nj-missing-ein-20261226'


def data(name):
    return json.loads((FIX/name).read_text(encoding='utf8'))


class MissingEinSources(unittest.TestCase):
    def test_original_source_files_match_provenance(self):
        manifest=data('manifest.json')
        self.assertEqual(len({x['organization']['ein'] for x in manifest['source_cases']}),3)
        for entry in manifest['files']:
            self.assertEqual(hashlib.sha256((FIX/entry['file']).read_bytes()).hexdigest(),entry['sha256'])

    def test_completed_wrong_entity_grid_can_exclude_a_missing_ein_row(self):
        # FHI's real response includes an unrelated wellness center without EIN.
        org=m.checker.Organization('Family Health International','237413005')
        grid=data('grid-65.json')
        self.assertTrue(m.nj_complete_grid_excludes_org(grid,org))
        self.assertEqual(len(nj_rows(grid)),2)

    def test_explicit_ein_exemption_keeps_competing_retired_row_separate(self):
        org=m.checker.Organization('Christian Legal Society','366101090')
        grid=data('grid-109.json')
        self.assertEqual(len(nj_rows(grid)),2)
        self.assertFalse(m.nj_complete_grid_excludes_org(grid,org))
        fields=[{a['Name']:a.get('DisplayValue') for a in r['Attributes']} for r in grid['Records']]
        matching=[r for r in fields if r.get('crsm_federalein')==org.ein]
        self.assertEqual(len(matching),1)
        self.assertEqual(matching[0]['crsm_filestanding'],'Exempt')
        other=[r for r in fields if not r.get('crsm_federalein')]
        self.assertEqual(other[0]['crsm_filestanding'],'Retired')
        self.assertNotEqual(matching[0].get('crsm_mailingstate'),other[0].get('crsm_mailingstate'))
        # No merge or automatic identity correction is made from the shared name.

    def test_real_unnumbered_missing_ein_uses_signed_review_and_original_pixels(self):
        org=m.checker.Organization('Christian Research Institute Inc.','226063412')
        self.assertTrue(m.nj_complete_public_zero(data('exact-ein-107.json')))
        grid=data('grid-107.json')
        self.assertFalse(m.nj_complete_grid_excludes_org(grid,org))
        mode=m.LAB_LOOKUP_MODE_CONTEXT.set('standard')
        try:
            # Supplemental availability control: absent independent address
            # corroboration must retain review. Original registry rows unchanged.
            # Values below are canonical aliases of this original source row.
            attrs={a['Name']:a.get('DisplayValue')or''for a in grid['Records'][0]['Attributes']}
            fields={key:attrs.get({'name':'crsm_name','accountnumber':'crsm_registrationnumber'}.get(key,key),'')for key in unnumbered.KEYS}
            native={'observed':{'fields':fields,'query':'Christian Research Institute',
                'url':unnumbered.URL,'name_fits':True}}
            # Readability was independently checked on this original native photo.
            image=(FIX/'native-107.jpg').read_bytes()
            url=data('manifest.json')['query_url']
            captured={org.ein:data('exact-ein-107.json'),org.organization_name:data('name-with-suffix-107.json'),
                      'Christian Research Institute':grid}
            packets={query:({'search':query,'page':1,'filter':None,'metaFilter':'','odataFilterQuery':'','nlSearchFilter':''},value,url)
                     for query,value in captured.items()}
            source_html=(FIX.parent/'nj-public-contract-20261226/public-search-fragment.html').read_text(encoding='utf8')
            page=CapturedGridPage(packets,source_html,unnumbered_source=native,image=image)
            with tempfile.TemporaryDirectory()as temporary:
                out=Path(temporary);store=snapshots.SQLiteStore(out/'archive.sqlite')
                with snapshots.CaptureRun(org.organization_name,org.ein,'NJ')as run:
                    with patch.object(m,'trial_identity',return_value={'origin':'local'}), \
                         patch.object(m,'known_names_for_ein',return_value=[]), \
                         patch.object(m,'reconciled_registry_address',return_value={'decision':'unavailable','basis':'Supplemental control: external corroboration unavailable.'}), \
                         patch.object(m,'licensed_charity_street_evidence',return_value=None):
                        result=m.search_nj_with_name_fallback(page,org)
                    self.assertFalse(result.success)
                    self.assertEqual(result.reason_code,unnumbered.REASON)
                    self.assertEqual(page.submitted,[org.ein,org.organization_name,'Christian Research Institute'])
                    context=result._cc_identity_review
                    self.assertFalse(context['search_complete'])
                    self.assertEqual(context['records'][0]['raw_status'],'Exempt')
                    self.assertFalse(context['records'][0]['ein'])
                    self.assertEqual(run.visual_adapter_facts[-1]['outcome'],'captured')
                    text='\n'.join(fields.values())
                    worker={**vars(result),'_worker_identity_review':context}
                    proof=archive_original(run,worker,image,text,unnumbered.URL,store,out,candidate_only=True)
                    self.assertTrue(proof['pixels_identical'])
                    context={**context,'records':proof['candidate_records']}
            base={**vars(result),'comments':'Identity remains unconfirmed.'}
            with patch.object(m,'trial_identity',return_value={'origin':'local'}), \
                 patch.object(m,'NY_CONNECTOR_SIGNING_KEY','synthetic-unit-test-key-only-'*3):
                m.attach_identity_review(base,context)
                view=base['identity_review'];candidate=view['candidates'][0]
                request={'token':view['token'],'state':'NJ','ein':org.ein,'candidate_id':candidate['id']}
                accepted=m.resolve_identity_review({**request,'action':'accept'},'fixture@example.com','fixture-device')
                self.assertEqual(accepted['status'],'Exempt')
                self.assertEqual(accepted.get('evidence_url'),proof['candidate_reference'])
                rejected=m.resolve_identity_review({**request,'action':'reject'},'fixture@example.com','fixture-device')
                self.assertNotEqual(rejected['status'],'Not Registered')
        finally:
            m.LAB_LOOKUP_MODE_CONTEXT.reset(mode)


if __name__=='__main__':
    unittest.main()
