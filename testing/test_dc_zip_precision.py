"""DC source-view ZIP precision, actual failed public records and adverse controls."""
import copy
import json
import os
from datetime import date
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as m
from deployment import dc_boss_discovery as d
from testing import test_dc_boss_discovery as f


class ZipPrecision(unittest.TestCase):
    def setUp(self):
        f.BossDiscovery.setUp(self)

    def test_actual_failed_source_preserves_both_licenses_and_uses_current_record(self):
        obs = json.loads((Path(__file__).parent/'fixtures/dc-boss-zip-precision-20261219.json').read_text(encoding='utf-8'))
        search = copy.deepcopy(obs['dc-boss-search'])
        source = copy.deepcopy(obs['dc-boss-finish'])
        s = f.scope('American Liver Foundation','362883000',search['request']['terms'])
        search['request'] = d.request(s,'discover',terms=s['terms'])
        for q in search['receipts']:
            q['submitted_at'] = s['issued']
            q['completed_at'] = time.time()
        receipts, targets = d.searches(s,search,master=m)
        self.assertEqual(len(targets),2)
        s.update(receipts=receipts,targets=targets)
        source['request'] = d.inspection_requests(s)[0]
        for detail in source['details']:
            detail['observed_at'] = time.time()
        details = d.completed_details(s,source)
        self.assertEqual(details[0][1]['Premise Address'],'39 BROADWAY, 2700, NEW YORK, NY, 10006 - 3003, USA')
        self.assertEqual(details[1][1]['License Status'],'Closed')
        # Public BOSS records are replayed verbatim; external office corroboration
        # is controlled offline, as in the shared master regression fixtures.
        with patch.object(m,'irs_office_conflict',return_value=False):
            result = d.interpret(m,s,details)
        self.assertEqual(result['matched_registry_identifier'],'69004892')
        self.assertEqual(result['status'],'Upcoming Filing')
        def current_office(ein,name,location,**kwargs):
            return {'decision':'conflict','registry_location':location,
                    'ein_linked_location':'West Orange, NJ'} if location else {'decision':'unavailable'}
        with patch.object(m,'irs_office_conflict',return_value=False), \
             patch.object(m,'reconciled_registry_address',side_effect=current_office), \
             patch.object(m,'licensed_charity_street_evidence',return_value={}):
            unresolved,records,review = d.interpret(m,s,details,include_records=True)
        self.assertFalse(unresolved.get('matched_registry_identifier'))
        self.assertIsNotNone(review)
        self.assertEqual({r['identifier'] for r in records},{'69004892','53004418'})
        for old,new in [('10006 - 3003','10007 - 3003'),('39 BROADWAY','40 BROADWAY'),
                        ('AMERICAN LIVER FOUNDATION (THE)','DIFFERENT FOUNDATION'),
                        ('69004892','69004893'),('05/31/2027','05/31/2028')]:
            bad = copy.deepcopy(source)
            bad['details'][0]['public_text'] = bad['details'][0]['public_text'].replace(old,new)
            with self.subTest(change=(old,new)), self.assertRaises(ValueError):
                d.completed_details(s,bad)

    def test_only_one_view_may_supply_more_postal_precision(self):
        base = '39 BROADWAY, 2700, NEW YORK, NY, 10006, USA'
        extended = base.replace('10006','10006 - 3003')
        self.assertTrue(d.same_source_address(base,extended))
        self.assertTrue(d.same_source_address(extended,base))
        self.assertTrue(d.same_source_address(base,base))
        self.assertTrue(d.same_source_address(extended,extended))
        self.assertTrue(d.same_source_address(extended,extended.replace(' - ','-')))
        for other in [extended.replace('3003','3004'),extended.replace('10006','10007'),
                      extended.replace('39 BROADWAY','40 BROADWAY'),
                      extended.replace('2700','2701'),extended.replace('NEW YORK','ALBANY'),
                      extended.replace(', NY,',', NJ,'),extended.replace('USA','CAN'),
                      extended.replace('10006 - 3003','100063003'),
                      extended.replace('10006 - 3003','10006 - 300'),
                      'N/A','',extended+' extra']:
            self.assertFalse(d.same_source_address(extended,other),other)
        self.assertFalse(d.same_source_address(base,base.replace('USA','CAN')))

    def test_500_distinct_newer_unconfirmed_licenses_cannot_be_hidden_by_old_closed_record(self):
        roster = json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({x['ein'] for x in roster}),500)
        def identity(org,row,state,deadline):
            row['match'] = {'decision':'accepted','reason':'MATCH_NAME_EXACT'}
            row['address_evidence'] = {'decision':'conflict' if row['modeled_outcome']=='conflict' else 'unavailable'}
            return row['modeled_outcome']
        with patch.object(m,'licensed_charity_identity',side_effect=identity):
            for item in roster:
                org = m.checker.Organization(item['name'],item['ein'])
                closed = dict(name=item['name'],identifier='10001',status='Closed / Withdrawn / Canceled',
                              renewal=date(2005,9,1),expiration=date(2007,8,31),modeled_outcome='accepted')
                current = dict(name=item['name']+' (THE)',identifier='10002',status='Upcoming Filing',
                               renewal=date(2025,3,27),expiration=date(2027,5,31),modeled_outcome='conflict')
                selected,review = m.select_licensed_charity(org,[closed,current],'DC',time.monotonic()+2)
                self.assertIsNone(selected);self.assertIn('newer open license',review)
                # Positively rejected different-entity records cannot obstruct the accepted closed record.
                rejected = dict(current,modeled_outcome='rejected')
                selected,review = m.select_licensed_charity(org,[closed,rejected],'DC',time.monotonic()+2)
                self.assertEqual(selected['identifier'],'10001');self.assertFalse(review)
                # A confirmed newer record remains eligible for ordinary date/status selection.
                confirmed = dict(current,modeled_outcome='accepted')
                selected,review = m.select_licensed_charity(org,[closed,confirmed],'DC',time.monotonic()+2)
                self.assertEqual(selected['identifier'],'10002');self.assertFalse(review)

    def test_500_distinct_organizations_keep_identity_period_address_and_negative_guards(self):
        roster = json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_text(encoding='utf-8'))
        self.assertEqual(len({x['ein'] for x in roster}),500)
        for item in roster:
            s,out = f.model(f.scope(item['name'],item['ein']),item['name'])
            original = s['targets'][0]['licenseeAddress']['fullAddress']
            # Fixture address is a US five-digit ZIP; only add precision to detail.
            import re
            extended = re.sub(r'(\d{5})(,\s*USA)$',r'\1 - 1234\2',original)
            self.assertNotEqual(original,extended)
            out['details'][0]['public_text'] = out['details'][0]['public_text'].replace(original,extended)
            self.assertEqual(len(d.completed_details(s,out)),1)
            both = copy.deepcopy(s)
            both['targets'][0]['licenseeAddress']['fullAddress'] = extended.replace('1234','5678')
            with self.assertRaises(ValueError):
                d.completed_details(both,out)
            for old,new in [(' - 1234',' - 123X'),(item['name'],item['name']+' OTHER ENTITY'),
                            ('400220000271','999999999999'),('12/31/2028','12/31/2029')]:
                bad = copy.deepcopy(out)
                bad['details'][0]['public_text'] = bad['details'][0]['public_text'].replace(old,new)
                with self.assertRaises(ValueError):
                    d.completed_details(s,bad)
            empty_scope = f.scope(item['name'],item['ein'])
            empty = f.searches(empty_scope,[])
            _,targets = d.searches(empty_scope,empty,master=m)
            self.assertEqual(targets,[])


if __name__=='__main__':
    unittest.main()
