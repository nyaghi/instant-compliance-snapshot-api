"""Observed CT lapse, both parsers, final classification and identity guards."""
import ast, copy, html, json, os, socket, subprocess, unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c

ROOT=Path(__file__).resolve().parents[1]
BASE='b3b2a1d'
FUNCTIONS={'ct_direct_result_from_row','ct_direct_result_from_text','true_status_from_body'}


class LapsedPrimary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prior=ast.parse(subprocess.check_output(['git','show',BASE+':registry_snapshot_server.py'],cwd=ROOT))
        cls.old={}
        for node in cls.prior.body:
            if getattr(node,'name',None) in FUNCTIONS:
                namespace=dict(vars(c));exec(compile(ast.Module(body=[node],type_ignores=[]),BASE,'exec'),namespace)
                cls.old[node.name]=namespace[node.name]
        cls.observed=json.loads((ROOT/'testing/fixtures/ct-saa-lapsed-20261216.json').read_bytes())

    def setUp(self):
        self.unexpected=[]
        def network(*args,**kwargs):
            self.unexpected.append(True);raise AssertionError('No registry requests in local validation')
        for obj,name,value in [(c,'known_names_for_ein',[]),(c,'trial_identity',None),(c,'is_reviewed_alias',False)]:
            p=patch.object(obj,name,return_value=value);p.start();self.addCleanup(p.stop)
        p=patch.object(socket.socket,'connect',side_effect=network);p.start();self.addCleanup(p.stop)

    def pair(self,case,status='LAPSED',reason='INACTIVE',expiry='11/30/2026',exempt=False):
        name=html.escape(case['name']);ident='CHR.0013090'+('-EXEMPT' if exempt else '')
        row=f'<tr><td><b class="forge-typography--headline6">{name}</b>'
        for label,value in [('Credential',ident),('Credential Description','PUBLIC CHARITY EXEMPT' if exempt else 'PUBLIC CHARITY'),('Status',status),('Status Reason',reason),('Expiration Date',expiry)]:
            row+=f'<b>{label}</b><p>{html.escape(value)}</p>'
        row+='</td></tr>'
        detail=f"Registration {ident} Name and Address {case['name']} Expiration Date {expiry} Status {status}"
        return row,detail

    def compare(self,case,row,detail,expected=None,old_expected=None):
        org=c.checker.Organization(case['name'],case['ein']);out=[]
        with patch.object(c,'ct_direct_detail_text',return_value=detail):
            for function in self.old.values():function.__globals__.update(vars(c))
            for route in ['ct_direct_result_from_row','ct_direct_result_from_text']:
                source=row if route.endswith('_row') else c.html_fragment_text(row)
                old,old_score=self.old[route](org,source,[case['name']],'https://www.elicense.ct.gov/lookup/licenselookup.aspx')
                new,new_score=getattr(c,route)(org,source,[case['name']],'https://www.elicense.ct.gov/lookup/licenselookup.aspx')
                self.assertIsNotNone(old);self.assertIsNotNone(new);self.assertEqual(old_score,new_score)
                self.assertEqual({k:v for k,v in vars(old).items() if k!='status'},
                                 {k:v for k,v in vars(new).items() if k!='status'})
                before=self.old['true_status_from_body'](old,detail)
                after=c.true_status_from_body(new,detail)
                if expected is None:self.assertEqual(after,before)
                else:self.assertEqual(after,expected)
                if old_expected is not None:self.assertEqual(before,old_expected)
                comments=c.comments_for_result(new,detail,after)
                self.assertIn(new.matched_registry_identifier,comments)
                if after=='Delinquent':
                    self.assertNotIn('classifies the status as Closed',comments)
                    if '2099' in detail:self.assertIn('does not override the recorded status',comments)
                out.append(dict(route=route,before=before,after=after))
        return out

    def test_observed_actual_search_card_and_detail(self):
        o=self.observed
        rows=self.compare({'name':'Society for American Archaeology','ein':'526046203'},o['row_html'],o['detail'],
                          'Delinquent','Closed / Withdrawn / Canceled')
        self.assertEqual(len(rows),2)

    def test_500_distinct_organizations_and_paired_statuses(self):
        cases=json.loads(Path(os.environ['CC_CT_ROSTER500']).read_bytes())
        self.assertEqual(len(cases),500);self.assertEqual(len({x['ein'] for x in cases}),500)
        results=[]
        conditions=[('LAPSED','INACTIVE','11/30/2026',False,'Delinquent','Closed / Withdrawn / Canceled'),
            ('EXPIRED','INACTIVE','11/30/2026',False,'Delinquent','Closed / Withdrawn / Canceled'),
            ('LAPSED','INACTIVE','',False,'Delinquent','Closed / Withdrawn / Canceled'),
            ('LAPSED','INACTIVE','12/31/2099',False,'Delinquent','Closed / Withdrawn / Canceled'),
            ('INACTIVE','INACTIVE','11/30/2026',False,None,None),
            ('ACTIVE','CURRENT','12/31/2099',False,None,None),
            ('ACTIVE','CURRENT','11/30/2026',False,None,None),
            ('CLOSED','INACTIVE','11/30/2026',False,None,None),
            ('WITHDRAWN','INACTIVE','11/30/2026',False,None,None),
            ('CANCELED','INACTIVE','11/30/2026',False,None,None),
            ('LAPSED','WITHDRAWN','11/30/2026',False,None,None),
            ('EXPIRED','CANCELED','11/30/2026',False,None,None),
            ('LAPSED','INACTIVE','11/30/2026',True,None,None)]
        for case in cases:
            outcomes=[]
            for status,reason,expiry,exempt,expected,before in conditions:
                row,detail=self.pair(case,status,reason,expiry,exempt)
                outcomes.extend(self.compare(case,row,detail,expected,before))
            row,detail=self.pair({'name':'Unrelated Organization Under Another Name','ein':case['ein']})
            org=c.checker.Organization(case['name'],case['ein'])
            with patch.object(c,'ct_direct_detail_text',return_value=detail):
                for route in ['ct_direct_result_from_row','ct_direct_result_from_text']:
                    source=row if route.endswith('_row') else c.html_fragment_text(row)
                    actual,score=getattr(c,route)(org,source,[case['name']],'https://www.elicense.ct.gov/')
                    self.assertIsNone(actual)
            results.append(dict(name=case['name'],ein=case['ein'],paired_parser_and_final_status_cases=len(outcomes),unrelated_identities_rejected=2))
        self.assertFalse(self.unexpected)
        if os.getenv('CC_CT_LAPSED_PROOF'):
            Path(os.environ['CC_CT_LAPSED_PROOF']).write_text(json.dumps(dict(passed=True,state='CT',
                distinct_organizations=500,controlled_paired_cases=13000,unrelated_identity_guards=1000,
                live_searches=0,unexpected_network_attempts=0,actual_SAA_fixture=True,rows=results),indent=2))

    def test_master_scope_only_two_CT_parsers_and_CT_final_status(self):
        old=copy.deepcopy(self.prior);new=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        previous={getattr(n,'name',None):n for n in old.body}
        for i,node in enumerate(new.body):
            if getattr(node,'name',None) in FUNCTIONS:new.body[i]=previous[node.name]
        self.assertEqual(ast.dump(old),ast.dump(new))
        before=self.old['true_status_from_body']
        # Outside CT the changed function is structurally byte-identical except
        # for its existing CT branch, verified by replacing that branch only.
        a=next(n for n in self.prior.body if getattr(n,'name',None)=='true_status_from_body')
        b=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf8'))
        b=next(n for n in b.body if getattr(n,'name',None)=='true_status_from_body')
        for i,node in enumerate(b.body):
            if isinstance(node,ast.If) and ast.unparse(node.test)=="state == 'CT'":b.body[i]=a.body[i]
        self.assertEqual(ast.dump(a),ast.dump(b))


if __name__=='__main__':unittest.main(verbosity=2)
