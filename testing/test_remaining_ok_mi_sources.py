"""Reported native sources and supplemental identity/transport controls.

Only original independently captured organizations count toward qualification.
Fake transports below replay those exact bytes; mutations are not new sources.
"""
import ast
import base64
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from pypdf import PdfReader
import registry_snapshot_server as m
from deployment import group_identity_review as group, mi_name_evidence as mi
from deployment import ok_first_pass as ok, ok_verified_filing as filing, state_snapshots as ss

F = Path(__file__).parent/'fixtures/ok-mi-remaining-20261224'


def original(path):
    raw=(F/path).read_bytes()
    hashes=json.loads((F/'PROVENANCE.json').read_bytes())['files']
    assert hashlib.sha256(raw).hexdigest()==hashes[path.as_posix()]
    return raw


def prior(name, module, path):
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
    source=subprocess.check_output(['git','show','e4ae27e:'+path],env=env).decode('utf8')
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name==name)
    namespace=dict(vars(module))
    exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-ABI','exec'),namespace)
    return namespace[name]


class SourceSession:
    def __init__(self):self.names=[]
    def request(self, method, url, **kwargs):
        query=(kwargs.get('data')or{}).get('ctl00$MainContent$txtName')
        if method=='GET':file='source-004.html'
        else:
            self.names.append(query)
            file={'AARP':'source-005.html','American Association of Retired Person':'source-007.html'}[query]
        raw=original(Path('MI')/file)
        return SimpleNamespace(status_code=200,url=url if method=='GET'else 'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx',
                               history=[],iter_content=lambda:[raw],close=lambda:None)


class MichiganOriginalSources(unittest.TestCase):
    def test_complete_broader_grid_covers_narrower_queries_without_hiding_aliases(self):
        org=m.checker.Organization('AARP','951985500')
        plan=['AARP','AARP VOTER EDUCATION','AARP VOTER EDUCATION FUND','American Association of Retired Person']
        with patch.object(m,'trial_identity',return_value=True),patch.object(m,'mi_name_fallback_queries',return_value=plan):
            source=SourceSession();unmatched=[]
            completed=m.mi_name_http_empty_queries(source,org,{},time.perf_counter()+20,unmatched_queries=unmatched)
            self.assertEqual(source.names,['AARP','American Association of Retired Person'])
            self.assertEqual(completed,['American Association of Retired Person'])
            self.assertEqual(unmatched,['AARP'])
            # The prior helper spends a request on the narrower query. That
            # unavailable response is not invented by this source replay.
            old_source=SourceSession()
            prior('mi_name_http_empty_queries',m,'registry_snapshot_server.py')(
                old_source,org,{},time.perf_counter()+20,unmatched_queries=[])
            self.assertIn('AARP VOTER EDUCATION',old_source.names)
        baseline=json.loads(original(Path('MI/PRIOR-LIVE-FAILURE.json')))
        self.assertTrue(all(x['row']['reason_code']=='GROUP_RECORD_LOOKUP_INCOMPLETE'for x in baseline['rows']))

    def test_related_ein_revalidates_same_check_sources_and_cache_is_destroyed(self):
        @mi.same_check
        def lookup(name,ein,state):
            first=SourceSession();second=SourceSession()
            for number,source in [('951985500',first),('237377940',second)]:
                found=m.mi_name_http_empty_queries(source,m.checker.Organization(name,number),{},time.perf_counter()+20,unmatched_queries=[])
                self.assertEqual(found,['American Association of Retired Person'])
            self.assertEqual(first.names,['AARP','American Association of Retired Person'])
            self.assertFalse(second.names)
        with patch.object(m,'trial_identity',return_value=True),patch.object(m,'mi_name_fallback_queries',return_value=['AARP','American Association of Retired Person']):
            lookup('AARP','951985500','MI')
        self.assertIsNone(mi.RESPONSES.get())

    def test_exact_ein_receipt_and_completed_original_history(self):
        from deployment.search_observation import start_transport,received
        from deployment.completed_response_history import remember
        result=json.loads(original(Path('MI/LOCAL-CANDIDATE.json')))
        self.assertEqual(result['status'],'Not Registered')
        self.assertEqual(result['reason_code'],'GROUP_AND_MEMBER_COMPLETED_NO_MATCH')
        record=result['_worker_search_history']
        self.assertEqual({e['query']['ein']for e in record['completed']if 'ein'in e['query']},{'95-1985500','23-7377940'})
        self.assertFalse(record['search_failed_receipts'])
        self.assertTrue(all(e['search_receipt']['outcome']=='Completed source response'for e in record['completed']))
        run=ss.CaptureRun('AARP','951985500','MI')
        with run:
            receipts=start_transport('https://www.ag.state.mi.us/CharitableTrust/frmDefault.aspx',{'ctl00$MainContent$txtName':'','ctl00$MainContent$txtEIN':'95-1985500'})
            self.assertEqual(len(receipts),1)
            response=SimpleNamespace(text=original(Path('MI/source-003.html')).decode('utf8'),status_code=200,history=[],url='https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx')
            received(receipts,200);remember(response,receipts)
            self.assertTrue(m.mi_http_completed_ein_empty(response,'95-1985500'))
            m.mi_record_completed_response(response,[])
            self.assertEqual(run.search_history_receipts[0]['returned_rows'],0)
            self.assertEqual(run.search_history_receipts[0]['observation_kind'],'validated_source_rows')

    def test_alias_on_a_complete_grid_cannot_be_discarded(self):
        raw=original(Path('MI/source-005.html')).decode('utf8')
        self.assertTrue(m.mi_http_complete_unmatched_grid(raw,m.checker.Organization('AARP','951985500'),1))
        self.assertFalse(m.mi_http_complete_unmatched_grid(raw,m.checker.Organization('AARP Foundation','521953592'),1))
        self.assertFalse(m.mi_http_complete_unmatched_grid(raw,m.checker.Organization('AARP','951985500'),2))
        self.assertFalse(m.mi_http_complete_unmatched_grid(raw.replace('gvNames','incompleteAliasTable'),m.checker.Organization('AARP','951985500'),1))


class OklahomaOriginalSources(unittest.TestCase):
    def test_current_issued_document_identifies_itself_without_old_blocked_certificate(self):
        packet=json.loads(original(Path('ok-tulsa-original.json')))
        scope=dict(packet['scope'],owner=['source-replay','offline'])
        outcome=packet['outcome'];details=outcome['candidate_details']
        old=next(d for d in details if d['identifier']=='4300600034')
        current=next(d for d in details if d['identifier']=='4312962630')
        def unavailable(number):
            self.assertIn(number,{r['document']for r in old['rows']})
            raise filing.CertificateUnavailable('Oklahoma returned HTTP 403 for the linked certificate.')
        with tempfile.TemporaryDirectory()as temp,patch.dict(os.environ,{'CC_OK_SOURCE_PUBLIC_KEYS':' '.join(packet['source_keys'])}),patch.object(m,'identity_fetch',side_effect=OSError('No additional source in replay')),patch.object(filing,'public_document',side_effect=unavailable),patch.object(socket.socket,'connect',side_effect=AssertionError('No network in source replay')):
            store=ss.SQLiteStore(str(Path(temp)/'source.sqlite'))
            with self.assertRaises(ok.FilingIdentityReview):
                prior('finish',ok,'deployment/ok_first_pass.py')(m,scope,outcome,store=store)
            result=ok.finish(m,scope,outcome,store=store)
            self.assertEqual(result['status'],'Upcoming Filing')
            self.assertEqual(result['computed_due_date'],'2027-06-19')
            self.assertEqual(result['matched_registry_identifier'],'4312962630')
            self.assertIn('pages 4, 5',result['comments'])
            meta,pdf=ss.saved_pdf(result['evidence_url'].split('/')[-1][:-4],store)
            rendered=PdfReader(io.BytesIO(pdf))
            source=PdfReader(io.BytesIO(base64.b64decode(current['source_originals'][0]['base64'])))
            self.assertEqual(len(rendered.pages),4)
            for index,original_index in [(1,0),(2,3),(3,4)]:
                self.assertEqual(rendered.pages[index].get_contents().get_data(),source.pages[original_index].get_contents().get_data())
            self.assertEqual(meta['identifier'],'4312962630')


if __name__=='__main__':unittest.main()
