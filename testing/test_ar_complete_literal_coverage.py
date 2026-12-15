"""Complete AR literal grids can cover generated probes, never reviewed identities."""
import ast,copy,json,os,subprocess,time,types,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
from urllib.parse import urlencode
import registry_snapshot_server as c
from deployment.validated_search_history import AR_RESULTS_URL

ROOT=Path(__file__).resolve().parents[1]
NEW=c.search_ar_precise
CHILD={'name':'Children and Nature Network','ein':'141959018',
 'aliases':['CHILDREN & NATURE NETWORK','CNATURENET','Children And Nature Network']}
BLOCKED='Children and Nature-Network'

def run(case,overrides=None,lookup=NEW,plan=None,stale=False):
    page=MagicMock();query=[''];calls=[];overrides=overrides or {}
    def fill(value):
        if value:query[0]=value
    def click(**kw):
        calls.append(query[0]);page.url=AR_RESULTS_URL+'?'+urlencode({'name':'Other Query' if stale else query[0]})
    page.locator.return_value.fill.side_effect=fill
    page.get_by_role.return_value.click.side_effect=click
    page.goto.side_effect=lambda *a,**kw:setattr(page,'url',c.AR_SEARCH_URL)
    def body(p):
        return 'Name Search' if '?' not in p.url else overrides.get(query[0],{}).get('body','Back to Search Form No Results Found')
    def rows(p,org=None):return copy.deepcopy(overrides.get(query[0],{}).get('rows',[]))
    token=c.REVIEWED_NAME_CONTEXT.set({case['ein']:tuple(case.get('aliases',[]))})
    try:
        with patch.object(c,'ar_wait_for_search_form',return_value=True),patch.object(c,'registry_page_body',side_effect=body),\
             patch.object(c,'ar_result_rows',side_effect=rows),patch.object(c,'safe_wait_for_network_idle'),\
             patch.object(c,'ar_wait_for_bound_result',return_value=True),\
             patch.object(c,'identity_fetch',side_effect=AssertionError('No live network in local validation')):
            if plan is None:result=lookup(page,c.checker.Organization(case['name'],case['ein']))
            else:
                with patch.object(c,'ar_reviewed_search_plan',return_value=(plan,{})):
                    result=lookup(page,c.checker.Organization(case['name'],case['ein']))
        return result,calls
    finally:c.REVIEWED_NAME_CONTEXT.reset(token)

def grid(query,names=None,footer=None):
    names=names or ['Unrelated Aardvark Quokka '+query+' Xylophone']
    rows=[dict(name=n,type='Charity',status='Current',registration_date='2026-01-01') for n in names]
    count=footer or f'Showing 1 to {len(rows)} of {len(rows)} entries'
    return dict(rows=rows,body='Back to Search Form Registration Date '+count+'\n<div>'+count+'</div>')

class CompleteLiteralCoverage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source=subprocess.check_output(['git','show','b5b6c38:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8')
        tree=ast.parse(source);node=next(n for n in tree.body if getattr(n,'name','')=='search_ar_precise')
        namespace=dict(c.__dict__);exec(compile(ast.Module(body=[node],type_ignores=[]),'baseline-ar','exec'),namespace)
        baseline=namespace['search_ar_precise']
        baseline=types.FunctionType(baseline.__code__,c.__dict__,baseline.__name__,baseline.__defaults__)
        baseline.__kwdefaults__=dict(_completed_empty_queries=None,_query_observations=None)
        cls.old=staticmethod(baseline)

    def test_actual_eleven_row_grid_covers_blocked_generated_spelling(self):
        path=os.getenv('CC_AR_ACTUAL_GRID',str(ROOT/'testing/fixtures/ar-nature-complete-20261215.json'))
        actual=json.loads(Path(path).read_bytes())
        source=dict(body=actual['text'],rows=[dict(zip(('name','type','status','registration_date'),r)) for r in actual['rows'][1:]])
        self.assertEqual(len(source['rows']),11)
        self.assertTrue(c.ar_complete_literal_result('Nature',source['body'],source['rows']))
        overrides={'Nature':source,BLOCKED:{'body':'403 ERROR Request blocked'}}
        before,oldcalls=run(CHILD,overrides,self.old)
        after,calls=run(CHILD,overrides)
        self.assertEqual(before.status,'Site Not Reachable');self.assertIn(BLOCKED,oldcalls)
        self.assertTrue(after.success);self.assertEqual(c.public_status(after),'Not Registered')
        self.assertNotIn(BLOCKED,calls)
        self.assertTrue(any('covered by complete literal' in s for s in after.source_attempts))

    def test_incomplete_count_or_unreadable_row_cannot_cover_generated_query(self):
        for source in [grid('Nature',footer='Showing 1 to 1 of 11 entries'),grid('Nature',footer='No count displayed'),
                       grid('Nature',names=['Unrelated row']),grid('Nature')|{'rows':[{'name':'Nature'}]}]:
            result,calls=run(CHILD,{'Nature':source,BLOCKED:{'body':'403 ERROR Request blocked'}})
            self.assertIn(BLOCKED,calls);self.assertFalse(result.success)

    def test_required_reviewed_name_is_never_skipped(self):
        case=CHILD|{'aliases':[*CHILD['aliases'],BLOCKED]}
        result,calls=run(case,{'Nature':grid('Nature'),BLOCKED:{'body':'403 ERROR Request blocked'}})
        self.assertIn(BLOCKED,calls);self.assertFalse(result.success)

    def test_unbound_broad_result_cannot_cover_generated_query(self):
        result,calls=run(CHILD,{'Nature':grid('Nature'),BLOCKED:{'body':'403 ERROR Request blocked'}},stale=True)
        self.assertIn(BLOCKED,calls);self.assertFalse(result.success)

    def test_pending_identity_and_wrong_ein_guards_remain(self):
        target=grid('Nature',names=['Children and Nature Network Foundation'])
        before,_=run(CHILD,{'Nature':target},self.old)
        after,_=run(CHILD,{'Nature':target})
        self.assertFalse(after.success)
        self.assertEqual(after.status,before.status)
        wrong=grid('Nature',names=[CHILD['name']]);wrong['rows'][0]['ein']='999999999'
        result,_=run(CHILD,{'Nature':wrong})
        self.assertNotIn(result.status,{'Current','Upcoming Filing','Exempt'})

    def test_receipts_do_not_survive_another_invocation(self):
        first,_=run(CHILD,{'Nature':grid('Nature'),BLOCKED:{'body':'403 ERROR Request blocked'}})
        second,calls=run(CHILD,{'Nature':grid('Nature',footer='Incomplete'),BLOCKED:{'body':'403 ERROR Request blocked'}})
        self.assertTrue(first.success);self.assertIn(BLOCKED,calls);self.assertFalse(second.success)

    def test_helper_rejects_wildcards_caps_and_ambiguous_counts(self):
        source=grid('Nature')
        for query in ['Na','Nature%','Nature_','Nature&',' Nature']:
            self.assertFalse(c.ar_complete_literal_result(query,source['body'],source['rows']))
        self.assertFalse(c.ar_complete_literal_result('Nature',source['body']+' Showing 1 to 2 of 2 entries',source['rows']))
        self.assertFalse(c.ar_complete_literal_result('Nature',source['body']+' (filtered from 9 total entries)',source['rows']))
        capped=grid('Nature',names=['Nature '+str(i) for i in range(100)])
        self.assertFalse(c.ar_complete_literal_result('Nature',capped['body'],capped['rows']))

    def test_only_approved_ar_functions_changed_since_yk(self):
        before=ast.parse(subprocess.check_output(['git','show','b5b6c38:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8'))
        after=ast.parse((ROOT/'registry_snapshot_server.py').read_text(encoding='utf-8'))
        after.body=[n for n in after.body if getattr(n,'name','')!='ar_complete_literal_result']
        old=next(n for n in before.body if getattr(n,'name','')=='search_ar_precise')
        new=next(n for n in after.body if getattr(n,'name','')=='search_ar_precise')
        after.body[after.body.index(new)]=old
        self.assertEqual(ast.dump(before),ast.dump(after))

    def test_actual_production_reader_duplicates_are_consistent_not_two_result_sets(self):
        actual=json.loads((ROOT/'testing/fixtures/ar-nature-runtime-document-20261215.json').read_bytes())
        page=MagicMock()
        page.locator.return_value.inner_text.return_value=actual['text']
        page.content.return_value=actual['html']
        body=c.registry_page_body(page)
        rows=[dict(zip(('name','type','status','registration_date'),row)) for row in actual['rows']]
        self.assertEqual(len(rows),11)
        self.assertEqual(body.count('Showing 1 to 11 of 11 entries'),2)
        source=subprocess.check_output(['git','show','7cf7e86:registry_snapshot_server.py'],cwd=ROOT).decode('utf-8')
        node=next(n for n in ast.parse(source).body if getattr(n,'name','')=='ar_complete_literal_result')
        namespace=dict(c.__dict__)
        exec(compile(ast.Module(body=[node],type_ignores=[]),'YL-reader-guard','exec'),namespace)
        self.assertFalse(namespace['ar_complete_literal_result']('Nature',body,rows))
        self.assertTrue(c.ar_complete_literal_result('Nature',body,rows))
        overrides={'Nature':dict(body=body,rows=rows),BLOCKED:{'body':'403 ERROR Request blocked'}}
        result,calls=run(CHILD,overrides)
        self.assertTrue(result.success)
        self.assertEqual(c.public_status(result),'Not Registered')
        self.assertNotIn(BLOCKED,calls)

    @unittest.skipUnless(os.getenv('CC_AR_ROSTER500'),'Recorded 500-organization roster required')
    def test_500_distinct_recorded_organizations(self):
        roster=json.loads(Path(os.environ['CC_AR_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({r['ein'] for r in roster}),500)
        proof=[]
        for case in roster:
            with self.subTest(ein=case['ein']):
                before,baseline_calls=run(case,lookup=self.old);after,_=run(case)
                self.assertEqual((after.success,after.status,after.matched_registry_identifier),
                                 (before.success,before.status,before.matched_registry_identifier))
                positive=dict(body='Back to Search Form Registration Date',rows=[dict(name=case['name'],type='Charity',status='Current',registration_date='2026-01-01',ein=case['ein'])])
                first=baseline_calls[0]
                oldpos,_=run(case,{first:positive},self.old);newpos,_=run(case,{first:positive})
                self.assertEqual((oldpos.status,oldpos.matched_registry_name),(newpos.status,newpos.matched_registry_name))
                self.assertEqual(newpos.status,'Current')
                # Each real organization also exercises a modeled complete-grid
                # continuation, with a generated spelling containing its literal.
                literal=next((w for w in case['name'].replace(',','').split() if w.isascii() and w.isalpha() and len(w)>=3),'Charity')
                probe='Generated '+literal+'-Continuation'
                modelplan=list(dict.fromkeys([*(literal if q.casefold()==literal.casefold() else q
                    for q in baseline_calls),literal,probe]))
                complete={literal:grid(literal),probe:{'body':'403 ERROR Request blocked'}}
                covered,calls=run(case,complete,plan=modelplan)
                self.assertNotIn(probe,calls)
                reference,_=run(case,{literal:grid(literal)},self.old,plan=modelplan)
                self.assertEqual((covered.success,covered.status),(reference.success,reference.status))
                bad={literal:grid(literal,footer='Showing 1 to 1 of 9 entries'),probe:{'body':'403 ERROR Request blocked'}}
                incomplete,calls=run(case,bad,plan=modelplan)
                self.assertFalse(incomplete.success)
                self.assertNotEqual(c.public_status(incomplete),'Not Registered')
                self.assertFalse(any(probe in text and 'covered by complete literal' in text
                                     for text in incomplete.source_attempts))
                proof.append(dict(ein=case['ein'],name=case['name'],paired_negative=after.status,paired_positive=newpos.status,
                                  complete_grid_coverage=covered.status,incomplete_grid_withheld=True))
        if os.getenv('CC_AR_PROOF500'):
            Path(os.environ['CC_AR_PROOF500']).write_text(json.dumps(dict(passed=True,state='AR',distinct_organizations=500,
                controlled_master_lookups=3500,live_searches=0,rows=proof),indent=2))

if __name__=='__main__':unittest.main()
