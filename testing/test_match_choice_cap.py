"""Shared signed-decision controls only; generated rows are not registry cases."""
import unittest
from unittest.mock import patch

import registry_snapshot_server as master

STATES='AL AK AR CA CO CT DC FL GA HI IL KS KY LA ME MD MA MI MN MS NV NH NJ NM NY NC ND OH OK OR PA RI SC TN VA WA WV WI'.split()


class RetainedCandidates(unittest.TestCase):
    def test_rejecting_three_visible_choices_cannot_erase_seven_undisplayed_records_in_any_state(self):
        owner=['local-qa@example.org','local-device']
        with patch.object(master,'trial_identity',return_value={'permanent_staging':True}), \
             patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-test-key'*4), \
             patch.object(master,'identity_fetch',side_effect=AssertionError('No external requests')), \
             patch.object(master,'log_event'):
            for state in STATES:
                with self.subTest(state=state):
                    data=dict(state=state,ein='123456789',organization_name='Controlled identity review',
                              status='Needs Review',success=False,comments='Controlled test',source_note='Controlled test')
                    rows=[dict(name='Controlled candidate '+str(i),identifier='TEST-'+str(i),
                               ein='',url='https://example.gov/record/'+str(i),raw_status='Unit-test stand-in',
                               status='Unable to Confirm',_identity_outcome='possible',match={'score':i*10}) for i in range(10)]
                    master.attach_identity_review(data,dict(records=rows,search_complete=True,owner=owner))
                    self.assertEqual(data['identity_review']['candidates'][0]['identifier'],'TEST-9')
                    self.assertEqual(rows[0]['identifier'],'TEST-0')
                    original=data['identity_review']['candidates'][:3]
                    for candidate in original:
                        data=master.resolve_identity_review(dict(token=data['identity_review']['token'],
                            candidate_id=candidate['id'],ein=data['ein'],state=state,action='reject'),*owner)
                    self.assertFalse(data['success'])
                    self.assertNotEqual(data['status'],'Not Registered')
                    record=master.identity_review_unpack(data['identity_review']['token'],*owner)
                    self.assertEqual(len(record['records']),10)
                    self.assertEqual(sum(row['id'] not in record['decisions'] for row in record['records']),7)


if __name__=='__main__':unittest.main()
