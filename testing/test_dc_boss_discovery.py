"""BOSS field fixtures and synthetic protocol controls; not source-coverage qualification."""
import base64,copy,io,json,os,re,socket,subprocess,tempfile,time,types,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as m
from deployment import dc_boss_discovery as d
from deployment import state_snapshots as snapshots
from PIL import Image,ImageDraw

FIXTURE=json.loads((Path(__file__).parent/'fixtures/dc-boss-discovery-source.json').read_text(encoding='utf-8'))
ADDRESS=['streetAddress1','streetAddress2','city','state','zip5','country','fullAddress']
FIELDS=['licenseId','licenseNumber','licenseeName','licenseActivity','licenseMultipleActivties','effectiveDate','licenseEndDate']

def scope(name='Society for Scholarly Publishing',ein='521104337',terms=None):
    now=time.time()-1
    return dict(kind=d.KIND,id='a'*32,ein=ein,name=name,alternate_names=[],terms=terms or [name],
        issued=now,source_expires=now+90,expires=now+120,owner=['local@example.test','local-device'],version=m.APP_VERSION)

def row(name=None):
    raw=copy.deepcopy(FIXTURE['search']['data']['licensingResults'][0])
    out={k:raw[k] for k in FIELDS};out['licenseeAddress']={k:raw['licenseeAddress'].get(k) for k in ADDRESS}
    if name:out['licenseeName']=name
    return out

def searches(s,rows):
    now=time.time()
    return dict(ok=True,request=d.request(s,'discover',terms=s['terms']),receipts=[
        dict(term=term,url=d.SEARCH,comparison='Contains',search_type='Business Name',complete=True,
             http_status=200,count=len(rows),rows=copy.deepcopy(rows),submitted_at=max(s['issued'],now-.1),completed_at=now)
        for term in s['terms']])

def text(fields):
    return 'License Information\n'+'\n'.join(k+'\n'+fields[k] for k in d.LABELS)+'\nLicensee Information\n'

def model(s,name,status='Active',expiration='12/31/2028'):
    r=row(name);r['licenseEndDate']=d.source_date(expiration).isoformat()+'T00:00:00'
    fields=d.detail_fields(d.search_row(row()),FIXTURE['detail'])
    fields.update(Licensee=name,**{'License Status':status,'Expiration Date':expiration})
    receipt,targets=d.searches(s,searches(s,[r]));s={**s,'receipts':receipt,'targets':targets}
    observed=dict(url=FIXTURE['detail']['url'],public_text=text(fields),observed_at=time.time())
    outcome=dict(ok=True,request=d.request(s,'inspect',targets=[dict(identifier=r['licenseNumber'],name=name,license_id=r['licenseId'])]),details=[observed])
    return s,outcome

class BossDiscovery(unittest.TestCase):
    def setUp(self):
        guard=patch.object(socket.socket,'connect',side_effect=AssertionError('No live network in local validation'))
        guard.start();self.addCleanup(guard.stop)
        for name,value in [('trial_identity',{'origin':'local'}),('reconciled_registry_address',{'decision':'corroborated','basis':'LOCAL MODELED same-EIN office'}),
                ('licensed_charity_foreign_ein',{}),('identity_irs_names',{}),('identity_source_result',{})]:
            q=patch.object(m,name,return_value=value);q.start();self.addCleanup(q.stop)
        q=patch.object(m,'NY_CONNECTOR_SIGNING_KEY','local-only-key-does-not-grant-live-access'*2);q.start();self.addCleanup(q.stop)

    def test_actual_positive_search_and_detail_keep_license_standing_separate_from_corporate_standing(self):
        s=scope();receipts,targets=d.searches(s,searches(s,[row()]))
        s.update(receipts=receipts,targets=targets)
        observed={**FIXTURE['detail'],'observed_at':time.time()}
        outcome=dict(ok=True,request=d.request(s,'inspect',targets=[dict(identifier=targets[0]['licenseNumber'],name=targets[0]['licenseeName'],license_id=targets[0]['licenseId'])]),details=[observed])
        values=d.completed_details(s,outcome)
        self.assertEqual(values[0][1]['License Status'],'Expired - Enforcement')
        result=d.interpret(m,s,values)
        self.assertEqual(result['status'],'Delinquent')
        self.assertEqual(result['matched_registry_identifier'],'400220000271')
        self.assertNotEqual(result['status'],'Revoked')
        self.assertEqual(FIXTURE['exact_query'][0]['matchType'],'Exact')

    def test_incomplete_changed_duplicate_and_other_query_results_cannot_establish_a_negative(self):
        s=scope(terms=['Primary Name','Reviewed Alias'])
        good=searches(s,[])
        variants=[]
        v=copy.deepcopy(good);v['receipts'].pop();variants.append(v)
        for key,value in [('term','Other Alias'),('complete',False),('count',True),('count',1),('http_status',500),
                          ('comparison','Exact Match'),('completed_at',s['source_expires']+1),('url','https://other.test/')]:
            v=copy.deepcopy(good);v['receipts'][0][key]=value;variants.append(v)
        for key,value in [('ein','999999999'),('discovery_schema',True),('run_id','b'*32),('expires_at',s['source_expires']+1)]:
            v=copy.deepcopy(good);v['request'][key]=value;variants.append(v)
        for v in variants:
            with self.subTest(change=v):
                with self.assertRaises(ValueError):d.searches(s,v)
        duplicate=searches(s,[row(),row()])
        with self.assertRaises(ValueError):d.searches(s,duplicate)
        changed=searches(s,[row()]);changed['receipts'][1]['rows'][0]['licenseeName']='Different Entity'
        with self.assertRaises(ValueError):d.searches(s,changed)

    def test_wrong_detail_number_name_activity_period_or_challenge_is_rejected(self):
        raw=d.search_row(row())
        for old,new in [('400220000271','999999999999'),('SOCIETY FOR SCHOLARLY PUBLISHING','SOCIETY FOR SCHOLARLY RESEARCH'),
                        ('Charitable Solicitation','General Business'),('Charitable Services','General Business'),
                        ('01/31/2024','01/31/2025'),('01/23/2022','02/30/2022')]:
            v={**FIXTURE['detail'],'public_text':FIXTURE['detail']['public_text'].replace(old,new)}
            with self.subTest(old=old):
                with self.assertRaises(ValueError):d.detail_fields(raw,v)
        v={**FIXTURE['detail'],'public_text':'User validation required\n'+FIXTURE['detail']['public_text']}
        with self.assertRaises(ValueError):d.detail_fields(raw,v)
        v={**FIXTURE['detail'],'url':'https://boss.dc.gov/business/info'}
        with self.assertRaises(ValueError):d.detail_fields(raw,v)

    def test_unknown_secondary_activities_and_unbounded_result_sets_do_not_become_absence(self):
        r=row();r['licenseMultipleActivties']=[{'activity':'Charitable Solicitation'}]
        with self.assertRaises(ValueError):d.search_row(r)
        r=row();r['licenseActivity']='General Business';r['licenseMultipleActivties']=['Charitable Solicitation']
        self.assertTrue(d.search_row(r)['charity'])
        r['licenseMultipleActivties']=None
        self.assertFalse(d.search_row(r)['charity'])
        s=scope();rows=[]
        for i in range(d.MAX_DETAILS+1):
            r=row();r['licenseNumber']=str(400220000271+i);rows.append(r)
        with self.assertRaises(ValueError):d.searches(s,searches(s,rows))

    def test_observed_women_in_science_names_cannot_establish_mathematics_identity(self):
        observed=json.loads((Path(__file__).parent/'fixtures/dc-boss-women-whitespace.json').read_bytes())
        s=scope('Association for Women in Mathematics, Inc.','237354959',terms=['Association for Women'])
        records=[]
        for raw in observed['body']['data']['licensingResults']:
            r={k:raw.get(k) for k in FIELDS};r['licenseeName']=r['licenseeName'].strip()
            r['licenseeAddress']={k:raw['licenseeAddress'].get(k) for k in ADDRESS}
            fields=d.detail_fields(d.search_row(row()),FIXTURE['detail'])
            fields.update(Licensee=r['licenseeName'],**{'License Number':r['licenseNumber']})
            records.append((d.search_row(r),fields))
        receipts,targets=d.searches(s,searches(s,[{k:v for k,v in r.items() if k!='charity'} for r,_ in records]));s.update(receipts=receipts,targets=targets)
        result=d.interpret(m,s,records)
        self.assertFalse(result.get('matched_registry_identifier'))
        self.assertNotIn(result['status'],{'Current','Upcoming Filing','Delinquent','Exempt'})

    def test_source_work_has_one_deadline_and_failure_does_not_invent_filing_status(self):
        s=scope();first=d.request(s,'discover',terms=s['terms'])
        second=d.request(s,'inspect',targets=[])
        self.assertEqual(first['expires_at'],second['expires_at'])
        self.assertEqual(first['expires_at'],s['source_expires'])
        failed=dict(ok=False,request=first,reason='source_verification_required')
        result=d.unavailable(s,failed)
        self.assertEqual(result['status'],'Site Not Reachable');self.assertFalse(result['success'])
        self.assertNotIn('matched_registry_identifier',result)
        expired={**s,'source_expires':s['issued']+91}
        with self.assertRaises(ValueError):d.request(expired,'discover',terms=s['terms'])

    def test_500_actual_master_plans_retain_reviewed_literals_and_reject_cross_owner_or_changed_phase(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        proof=[];owner=['local@example.test','local-device']
        for item in roster:
            plan=d.handle(m,dict(action='dc-boss-start',organization_name=item['name'],ein=item['ein'],
                alternate_names=item.get('aliases',[])),owner)
            signed=m.identity_review_unpack(plan['token'],*owner)
            for required in [item['name'],*signed['alternate_names']]:
                # Required names may have legal-suffix retrieval forms; the
                # established planner, not this adapter, owns those forms.
                self.assertTrue(any(m.normalized_match_name(required)==m.normalized_match_name(term)
                    for term in signed['original_terms']),(required,signed['original_terms']))
            complete=d.handle(m,dict(action='dc-boss-search',token=plan['token'],outcome=searches(signed,[])),owner)
            self.assertEqual(complete['phase'],'complete');self.assertEqual(complete['result']['status'],'Not Registered')
            with self.assertRaises(ValueError):
                d.handle(m,dict(action='dc-boss-search',token=plan['token'],outcome=searches(signed,[])),['other@example.test','other-device'])
            with self.assertRaises(ValueError):
                d.handle(m,dict(action='dc-boss-finish',token=plan['token'],outcome=searches(signed,[])),owner)
            proof.append(dict(name=item['name'],ein=item['ein'],terms=signed['terms'],owner_bound=True,phase_bound=True))
        if os.environ.get('CC_DC_BOSS_PROOF'):
            Path(os.environ['CC_DC_BOSS_PROOF']).with_name('DC-BOSS-SIGNED-PLANS500.json').write_text(json.dumps(
                dict(distinct_organizations=500,models='Actual master plans with controlled empty responses; not live searches',rows=proof),indent=2),encoding='utf-8')

    def test_actual_failed_rush_plan_preserves_all_sixteen_terms_and_reviewed_aliases(self):
        actual=json.loads((Path(__file__).parent/'fixtures/dc-boss-rush-reviewed-plan.json').read_bytes())
        owner=['local@example.test','local-device']
        result=d.handle(m,dict(action='dc-boss-start',organization_name=actual['name'],ein=actual['ein'],
            alternate_names=actual['aliases']),owner)
        scope=m.identity_review_unpack(result['token'],*owner)
        self.assertEqual(scope['original_terms'],actual['terms'])
        self.assertTrue(all(any(query.casefold() in term.casefold() for query in scope['terms']) for term in actual['terms']))
        self.assertTrue(any(query.casefold() in 'The Women'.casefold() for query in scope['terms']))
        self.assertEqual(result['request']['expires_at']-result['request']['issued_at'],90)

    def test_500_boss_plans_keep_all_required_names_and_multiword_forms_without_generated_single_word_overflow(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({r['ein'] for r in roster}),500)
        proof=[];owner=['local@example.test','local-device']
        for item in roster:
            aliases=m.normalize_reviewed_names(item.get('aliases',[]),item['ein'])
            context=m.REVIEWED_NAME_CONTEXT.set({item['ein']:tuple(aliases)})
            try:required,generated=m.licensed_charity_names(m.checker.Organization(item['name'],item['ein']))
            finally:m.REVIEWED_NAME_CONTEXT.reset(context)
            plan=d.start(m,dict(organization_name=item['name'],ein=item['ein'],alternate_names=aliases),owner)
            signed=m.identity_review_unpack(plan['token'],*owner);terms=signed['terms']
            self.assertTrue(set(required).issubset(signed['original_terms']))
            self.assertTrue({x for x in generated if len(re.findall(r'\w+',x))>1}.issubset(signed['original_terms']))
            self.assertTrue(all(any(query.casefold() in term.casefold() for query in terms) for term in signed['original_terms']))
            for term in terms:
                if term not in required and len(re.findall(r'\w+',term))<=1:
                    self.assertRegex(term,r'^[A-Z]{4,8}$')
                    self.assertTrue(any(re.search(r'\b'+re.escape(term)+r'\b',name) for name in required))
                    self.assertGreaterEqual(len(signed['contains_coverage'][term]),2)
            self.assertEqual(len(set(terms)),len(terms));self.assertEqual(plan['request']['terms'],terms)
            self.assertEqual(plan['request']['expires_at']-plan['request']['issued_at'],90)
            # A required one-word reviewed alias survives even though generic fragments do not.
            one=d.start(m,dict(organization_name=item['name'],ein=item['ein'],alternate_names=[*aliases,'UNICEF']),owner)
            self.assertIn('UNICEF',one['request']['terms'])
            proof.append(dict(ein=item['ein'],name=item['name'],required=required,terms=terms,
                              removed_generated_fragments=[x for x in generated if x not in terms],one_word_reviewed_alias_preserved=True))
        if os.environ.get('CC_DC_BOSS_PLAN_PROOF'):
            Path(os.environ['CC_DC_BOSS_PLAN_PROOF']).write_text(json.dumps(dict(passed=True,state='DC',distinct_organizations=500,
                live_searches=0,all_required_names_preserved=True,all_generated_multiword_forms_preserved=True,rows=proof),indent=2))

    def test_actual_children_nature_required_names_survive_without_95_and_458_unrelated_broad_license_sets(self):
        actual=json.loads((Path(__file__).parent/'fixtures/dc-boss-children-broad-plan.json').read_bytes())
        plan=d.start(m,dict(organization_name=actual['name'],ein=actual['ein'],alternate_names=actual['aliases']),['local@example.test','local-device'])
        signed=m.identity_review_unpack(plan['token'],'local@example.test','local-device')
        self.assertEqual(signed['original_terms'],actual['completed_narrow_terms'])
        self.assertIn('CNATURENET',plan['request']['terms'])
        self.assertNotIn('Nature',plan['request']['terms']);self.assertNotIn('Network',plan['request']['terms'])
        # These source failures must remain uncertain if a source operation is incomplete.
        signed=m.identity_review_unpack(plan['token'],'local@example.test','local-device')
        for reason in ['source_pagination_unverified','source_response_incomplete']:
            result=d.unavailable(signed,dict(ok=False,reason=reason,request=d.request(signed,'discover',terms=signed['terms'])))
            self.assertFalse(result['success']);self.assertNotEqual(result['status'],'Not Registered')

    def test_original_image_archives_only_its_signed_license_and_preserves_verified_status(self):
        s,outcome=model(scope(),'Society for Scholarly Publishing','Expired - Enforcement','01/31/2024')
        response=d.finish(m,s,outcome)
        self.assertEqual(response['phase'],'capture')
        captured=m.identity_review_unpack(response['token'],*s['owner'])
        request=response['requests'][0]
        fields=d.detail_fields(s['targets'][0],outcome['details'][0])
        image=Image.new('RGB',(900,700),'white');ImageDraw.Draw(image).text((20,20),'LOCAL MODELED IMAGE — NOT STATE EVIDENCE',fill='black')
        output=io.BytesIO();image.save(output,format='PNG')
        original=dict(ok=True,request=request,url=FIXTURE['detail']['url'],public_text=outcome['details'][0]['public_text'],
            source_fields=fields,captured_at=time.time(),image=base64.b64encode(output.getvalue()).decode())
        with tempfile.TemporaryDirectory() as folder,patch('deployment.dc_pixel_binding.validate',
                return_value={'schema':1,'modeled_protocol_transport_only':True}):
            store=snapshots.SQLiteStore(str(Path(folder)/'local.db'))
            result=d.capture(m,captured,[original],store=store)
            self.assertEqual(result['status'],response['result']['status'])
            self.assertEqual(result['matched_registry_identifier'],request['identifier'])
            self.assertEqual(result['renewal_date_type'],'current_issue_date')
            self.assertEqual(result['renewal_filing_label'],'Current registration issued')
            ident=result['evidence_url'].split('/')[-1].split('.')[0]
            meta,pdf=snapshots.saved_pdf(ident,store)
            self.assertEqual(meta['identifier'],request['identifier']);self.assertTrue(pdf.startswith(b'%PDF'))
            for key,value in [('License Number','999999999999'),('License Status','Active')]:
                wrong=copy.deepcopy(original);wrong['source_fields'][key]=value
                with self.assertRaises(ValueError):d.capture(m,captured,[wrong],store=store)

            # Browser and API clocks differ; tolerate that difference without
            # extending the signed source-work deadline or accepting stale pixels.
            fixed=time.time()
            with patch.object(d.time,'time',return_value=fixed):
                for stamp in [request['issued_at']-3,fixed+3]:
                    shifted={**original,'captured_at':stamp}
                    result=d.capture(m,captured,[shifted],store=store)
                    self.assertEqual(result['matched_registry_identifier'],request['identifier'])
                    self.assertEqual(result['status'],response['result']['status'])
                for stamp in [request['issued_at']-6,fixed+6,request['expires_at']+.01]:
                    with self.assertRaises(ValueError):
                        d.capture(m,captured,[{**original,'captured_at':stamp}],store=store)

    def test_500_clock_skew_receipts_and_details_reject_stale_future_and_expired_work(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len({item['ein'] for item in roster}),500)
        baseline_sha='f7f232924909ad4b558581c259483d205c7ac2f5'
        old_source=subprocess.check_output(['git','show',baseline_sha+':deployment/dc_boss_discovery.py'],
                                         cwd=Path(__file__).resolve().parents[1])
        old=types.ModuleType('dc_boss_yy_clock_counterfactual')
        exec(compile(old_source,baseline_sha+':deployment/dc_boss_discovery.py','exec'),old.__dict__)
        fixed=time.time();proof=[]
        with patch.object(d.time,'time',return_value=fixed):
            for item in roster:
                s=scope(item['name'],item['ein']);s.update(issued=fixed-.1,source_expires=fixed+89.9,expires=fixed+119.9)
                local,details=model(s,item['name'])
                for stamp in [s['issued']-3,fixed+3]:
                    receipt=searches(s,[])
                    receipt['receipts'][0].update(submitted_at=stamp,completed_at=stamp)
                    self.assertEqual(d.searches(s,receipt)[1],[])
                    with self.assertRaises(ValueError):old.searches(s,receipt)
                    observation=copy.deepcopy(details);observation['details'][0]['observed_at']=stamp
                    self.assertEqual(d.completed_details(local,observation)[0][0]['licenseeName'],item['name'])
                    with self.assertRaises(ValueError):old.completed_details(local,observation)
                for stamp in [s['issued']-6,fixed+6,s['source_expires']+.01,float('nan'),float('inf')]:
                    receipt=searches(s,[]);receipt['receipts'][0].update(submitted_at=stamp,completed_at=stamp)
                    with self.assertRaises(ValueError):d.searches(s,receipt)
                    observation=copy.deepcopy(details);observation['details'][0]['observed_at']=stamp
                    with self.assertRaises(ValueError):d.completed_details(local,observation)
                inverted=searches(s,[]);inverted['receipts'][0].update(submitted_at=fixed+1,completed_at=fixed)
                with self.assertRaises(ValueError):d.searches(s,inverted)
                # Future-tolerance must never move the absolute 90-second ceiling.
                near_end={**s,'issued':fixed-89,'source_expires':fixed+1,'expires':fixed+31}
                receipt=searches(near_end,[]);receipt['receipts'][0].update(submitted_at=fixed+2,completed_at=fixed+2)
                with self.assertRaises(ValueError):d.searches(near_end,receipt)
                self.assertEqual(d.request(s,'discover',terms=s['terms'])['expires_at'],s['source_expires'])
                proof.append(dict(name=item['name'],ein=item['ein'],accepted_clock_offsets=[-3,3],
                                  old_build_rejects_both=True,stale_future_nonfinite_and_deadline_rejected=True))
        if os.environ.get('CC_DC_BOSS_CLOCK_PROOF'):
            Path(os.environ['CC_DC_BOSS_CLOCK_PROOF']).write_text(json.dumps(dict(passed=True,state='DC',
                distinct_organizations=500,live_searches=0,baseline=baseline_sha,source_seconds=90,
                token_seconds=120,clock_tolerance_seconds=5,rows=proof),indent=2),encoding='utf-8')

    def test_partial_source_receipts_are_archived_as_incomplete_not_as_a_negative_or_snapshot(self):
        from deployment import search_history
        s=scope(terms=['First Full Name','Reviewed Alternate'])
        partial=searches(s,[])['receipts'][:1]
        failed=dict(ok=False,request=d.request(s,'discover',terms=s['terms']),
                    reason='source_http_500',receipts=partial)
        with tempfile.TemporaryDirectory() as folder:
            store=snapshots.SQLiteStore(str(Path(folder)/'local.db'))
            negative=d.prepare_details(m,s,searches(s,[]),store=store)['result']
            self.assertEqual(negative['status'],'Not Registered')
            self.assertIn('search_history_url',negative)
            result=d.unavailable(s,failed,store=store)
            self.assertEqual(result['status'],'Site Not Reachable')
            self.assertFalse(search_history.history_only_result(result));self.assertNotIn('evidence_url',result)
            ident=result['search_history_url'].split('/')[2]
            _,doc,_=search_history.loaded(ident,store)
            self.assertEqual(len(doc['queries']),1)
            self.assertIs(doc['incomplete_search'],True)
            wrong={**failed,'reason':'source_rendered_rows_changed'}
            self.assertEqual(d.unavailable(s,wrong,store=store)['status'],'Unable to Confirm')

    def test_500_distinct_recorded_organizations_required_aliases_and_adverse_source_contracts(self):
        roster=json.loads(Path(os.environ['CC_DC_BOSS_ROSTER500']).read_bytes())
        self.assertEqual(len(roster),500);self.assertEqual(len({x['ein'] for x in roster}),500)
        proof=[]
        for item in roster:
            s=scope(item['name'],item['ein'],[item['name'],item['name']+' LOCAL MODELED ALIAS'])
            positives=[]
            for raw,expiry,expected in [('Active','12/31/2028','Current'),('Expired - Enforcement','01/31/2024','Delinquent'),
                                        ('Revoked','12/31/2028','Revoked'),('Active Pending Renewal','01/31/2024','Pending')]:
                local,outcome=model(s,item['name'],raw,expiry)
                details=d.completed_details(local,outcome)
                result=d.interpret(m,local,details)
                self.assertEqual(result['status'],expected,(item['name'],raw,result.get('comments')))
                # Existing master projection may display the legal side of
                # an entered "legal name DBA brand". Keep that established
                # behavior while binding the source-issued license number.
                self.assertEqual(result['organization_name'],item['name'])
                self.assertEqual(result['matched_registry_identifier'],'400220000271')
                positives.append(expected)
            empty=searches(s,[]);receipts,targets=d.searches(s,empty)
            absent=d.interpret(m,{**s,'receipts':receipts,'targets':targets},[])
            self.assertEqual(absent['status'],'Not Registered')
            incomplete=copy.deepcopy(empty);incomplete['receipts'].pop()
            with self.assertRaises(ValueError):d.searches(s,incomplete)
            wrong=model(s,item['name'])[1];wrong['details'][0]['public_text']=wrong['details'][0]['public_text'].replace(item['name'],'Completely Different Organization')
            local,_=model(s,item['name'])
            with self.assertRaises(ValueError):d.completed_details(local,wrong)
            proof.append(dict(name=item['name'],ein=item['ein'],controlled_statuses=positives,complete_negative=True,
                              missing_alias_rejected=True,wrong_identity_rejected=True))
        if os.environ.get('CC_DC_BOSS_PROOF'):
            Path(os.environ['CC_DC_BOSS_PROOF']).write_text(json.dumps(dict(distinct_organizations=500,
                source_conditions='Controlled offline models using actual organization inputs, not live registry searches',
                passed=True,state='DC',live_searches=0,cases=3500,rows=proof),indent=2),encoding='utf-8')

if __name__=='__main__':unittest.main()
