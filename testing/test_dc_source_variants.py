"""Native legacy record and complete CARE source history; no renamed data."""
import base64,copy,gzip,hashlib,json,socket,subprocess,time,types,unittest,zlib
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as master
from deployment import dc_boss_discovery as dc
from deployment import dc_boss_evidence as evidence

ROOT=Path(__file__).resolve().parents[1]
LEGACY=Path(__file__).parent/'fixtures/dc-legacy-issued-license-20261223'
CARE=Path(__file__).parent/'fixtures/dc-care-complete-search-20261223'
OLD='192e52d2a2bf841f420669fac3c6b32369c0fe4e'

class SourceVariants(unittest.TestCase):
    def setUp(self):
        guard=patch.object(socket.socket,'connect',side_effect=OSError('Offline source replay'))
        guard.start();self.addCleanup(guard.stop)
        key=patch.object(master,'NY_CONNECTOR_SIGNING_KEY','local-variant-test-key-not-valid-in-a-deployment'*2)
        key.start();self.addCleanup(key.stop)

    def test_original_four_digit_charitable_record_is_retained_and_detail_bound(self):
        original=json.loads((LEGACY/'source.json').read_bytes());source=original['raw_row']
        keys={'licenseId','licenseNumber','licenseeName','licenseActivity','licenseMultipleActivties','effectiveDate','licenseEndDate','licenseeAddress'}
        row={k:copy.deepcopy(source[k]) for k in keys}
        row['licenseeAddress']={k:row['licenseeAddress'].get(k) for k in ['streetAddress1','streetAddress2','city','state','zip5','country','fullAddress']}
        previous=types.ModuleType('previous_dc')
        exec(compile(subprocess.check_output(['git','show',OLD+':deployment/dc_boss_discovery.py'],cwd=ROOT),'previous_dc.py','exec'),previous.__dict__)
        with self.assertRaisesRegex(ValueError,'charity license number invalid'):previous.search_row(row)
        parsed=dc.search_row(row);self.assertTrue(parsed['charity'])
        fields=dc.detail_fields(row,dict(url=original['detail_url'],public_text=original['public_text']))
        self.assertEqual(fields['License Number'],'8613');self.assertEqual(fields['License Status'],'Closed')
        self.assertEqual(hashlib.sha256((LEGACY/'source.png').read_bytes()).hexdigest(),original['image_sha256'])
        changed=copy.deepcopy(row);changed['licenseNumber']='8612'
        with self.assertRaises(ValueError):dc.detail_fields(changed,dict(url=original['detail_url'],public_text=original['public_text']))
        for number in ['1','123','ABCD','8613-extra']:
            with self.assertRaises(ValueError):dc.search_row({**row,'licenseNumber':number})

    def test_inspection_and_evidence_transports_allow_the_same_native_legacy_number(self):
        f=json.loads((LEGACY/'source.json').read_bytes());r=f['raw_row'];now=time.time()
        request=dict(state='DC',ein='131685039',name=r['licenseeName'],url=dc.SEARCH,run_id='a'*32,
                     issued_at=now-1,expires_at=now+30,operation='detail',deadline_schema=1,
                     identifier=r['licenseNumber'],raw_status='Closed',expiration='2003-08-31')
        self.assertIsNotNone(evidence.fields(f['detail_url'],f['public_text'],request))
        inspect={k:request[k] for k in ['state','ein','name','url','run_id','issued_at','expires_at']}
        inspect.update(operation='inspect',discovery_schema=1,targets=[dict(identifier=r['licenseNumber'],name=r['licenseeName'],license_id=r['licenseId'])])
        code="const fs=require('fs'),a=require('./deployment/staging_connector/dc-boss-discovery.js'),b=require('./deployment/staging_connector/dc-boss-source.js');const p=JSON.parse(fs.readFileSync(0,'utf8'));process.stdout.write(JSON.stringify([a.valid(p.inspect),b.valid(p.detail)]));"
        self.assertEqual(json.loads(subprocess.check_output(['node','-e',code],input=json.dumps(dict(inspect=inspect,detail=request)).encode(),cwd=ROOT)),[True,True])

    def test_real_complete_history_fits_the_existing_signing_bound_without_losing_rows(self):
        fixture=json.loads((CARE/'manifest.json').read_bytes());org=fixture['organization'];owner=['source@example.test','source-device']
        with patch.dict(master.PUBLIC_PROFILE_CACHE,{org['ein']:{'organization':fixture['profile']}}):
            started=dc.start(master,dict(organization_name=org['name'],ein=org['ein'],alternate_names=org['aliases']),owner)
            scope=master.identity_review_unpack(started['token'],*owner)
            receipts=[];now=time.time()
            for query in fixture['searches']:
                raw=gzip.decompress((CARE/query['file']).read_bytes());self.assertEqual(hashlib.sha256(raw).hexdigest(),query['source_sha256'])
                code="const fs=require('fs'),d=require('./deployment/staging_connector/dc-boss-discovery.js');process.stdout.write(JSON.stringify(d.publicRows(JSON.parse(fs.readFileSync(0,'utf8')))));"
                rows=json.loads(subprocess.check_output(['node','-e',code],input=raw,cwd=ROOT))
                receipts.append(dict(term=query['term'],url=dc.SEARCH,search_type='Business Name',comparison='Contains',http_status=200,
                                     complete=True,count=len(rows),rows=rows,submitted_at=now-.01,completed_at=now))
            outcome=dict(ok=True,request=started['request'],receipts=receipts)
            retained,targets=dc.searches(scope,outcome,master=master)
            self.assertEqual(len(retained[0]['rows']),1532)
            with self.assertRaisesRegex(ValueError,'Too many candidate details'):master.identity_review_pack({**scope,'receipts':retained,'targets':targets})
            prepared=dc.prepare_details(master,scope,outcome)
            self.assertEqual(prepared['phase'],'inspect');self.assertLessEqual(len(prepared['token']),250065)
            decoded=master.identity_review_unpack(prepared['token'],*owner)
            self.assertEqual(dc.retained_receipts(decoded),retained)
            with self.assertRaises(ValueError):master.identity_review_unpack(prepared['token'],owner[0],'other-device')

    def test_compact_history_rejects_corruption_trailing_data_and_expansion_over_bound(self):
        value=dc.compact_receipts([dict(term='Native-source-control',rows=[{'name':'x'*300}]*300)])
        self.assertIsInstance(value,dict)
        bad=[]
        for changes in [dict(size=True),dict(size=value['size']+1),dict(encoding='unknown'),dict(content='invalid-base64!')]:
            bad.append({**value,**changes})
        bad.append({**value,'content':base64.b64encode(base64.b64decode(value['content'])+b'trailing').decode()})
        bad.append(dict(encoding='zlib-json-v1',size=dc.MAX_RECEIPT_BYTES,content=base64.b64encode(zlib.compress(b' '* (dc.MAX_RECEIPT_BYTES+1))).decode()))
        for item in bad:
            with self.subTest(item=set(item)),self.assertRaises(ValueError):dc.retained_receipts({'receipts':item})

if __name__=='__main__':unittest.main()
