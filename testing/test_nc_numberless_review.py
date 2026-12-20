"""Actual NC source rows in controlled identity/signature workflows; not 500 cases."""
import copy
import time
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from testing.test_nc_source_contract import DENIED
from testing.test_nc_numberless_exempt import PENDING


class NumberlessReview(unittest.TestCase):
    def signed(self, raw, complete=True):
        row=master.nc_charity_record_evidence(copy.deepcopy(raw))
        org=master.checker.Organization(row['name'],'123456789')
        result=master.licensed_charity_result(org,'NC',[row],time.monotonic()+5,row['url'])
        self.assertFalse(result.success)
        context=result._cc_identity_review
        context.update(search_complete=complete,owner=['local-qa@example.org','local-device'])
        data=dict(state='NC',ein=org.ein,organization_name=org.organization_name,
                  status=result.status,success=False,source_url=row['url'],
                  comments=result.source_note,source_note=result.source_note)
        master.attach_identity_review(data,context)
        return data

    def decide(self, data, action):
        review=data['identity_review']
        return master.resolve_identity_review(dict(token=review['token'],
            candidate_id=review['candidates'][0]['id'],ein=data['ein'],state='NC',action=action),
            'local-qa@example.org','local-device')

    def test_numberless_pending_and_denied_require_signed_identity_decisions(self):
        with patch.object(master,'trial_identity',return_value={'permanent_staging':True}), \
             patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-test-key'*4), \
             patch.object(master,'identity_fetch',side_effect=AssertionError('No external requests')), \
             patch.object(master,'log_event'):
            for raw,status in [(PENDING,'Pending'),(DENIED,'Unable to Confirm')]:
                with self.subTest(source=raw['CSL Legal Name']):
                    data=self.signed(raw)
                    candidate=data['identity_review']['candidates'][0]
                    self.assertEqual(candidate['raw_status'],raw['Status'])
                    self.assertEqual(candidate['source_url'],raw['profile_url'])
                    self.assertTrue(candidate['identifier'].startswith('NCAPP-'))
                    accepted=self.decide(data,'accept')
                    self.assertEqual(accepted['status'],status)
                    self.assertEqual(accepted['success'],status=='Pending')
                    self.assertFalse(accepted.get('computed_due_date'))
                    self.assertEqual(accepted['matched_registry_name'],raw['CSL Legal Name'])
                    self.assertEqual(accepted['raw_status_text'],raw['Status'])
                    rejected=self.decide(data,'reject')
                    self.assertEqual(rejected['status'],'Not Registered')
                    self.assertTrue(rejected['success'])
                    cleared=self.decide(accepted,'clear')
                    self.assertFalse(cleared['success'])
                    self.assertEqual(cleared['identity_review']['candidates'][0]['decision'],'')

    def test_rejecting_numberless_identity_does_not_complete_an_incomplete_search(self):
        with patch.object(master,'trial_identity',return_value={'permanent_staging':True}), \
             patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-test-key'*4), \
             patch.object(master,'identity_fetch',side_effect=AssertionError('No external requests')), \
             patch.object(master,'log_event'):
            data=self.signed(DENIED,complete=False)
            rejected=self.decide(data,'reject')
            self.assertEqual(rejected['status'],'Unable to Confirm')
            self.assertFalse(rejected['success'])
            payload=dict(token=data['identity_review']['token'],candidate_id=data['identity_review']['candidates'][0]['id'],
                         ein=data['ein'],state='NC',action='accept')
            with self.assertRaises(ValueError):
                master.resolve_identity_review(payload,'local-qa@example.org','other-device')


if __name__=='__main__':unittest.main()
