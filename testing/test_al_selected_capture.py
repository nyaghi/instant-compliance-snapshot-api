import base64
import copy
import hashlib
import io
import json
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from deployment import al_final_empty as recovery
from deployment import state_snapshots as snapshots


class CaptureStore:
    def save(self, metadata, raw):
        return hashlib.sha256(raw + metadata['identifier'].encode()).hexdigest()


class SignedContinuation:
    def ny_connector_pack(self, record):
        self.record = copy.deepcopy(record)
        return 'local-signed-continuation'


def image_bytes(label):
    image = Image.new('RGB', (640, 180), 'white')
    if label:
        ImageDraw.Draw(image).text((12, 40), label, fill='black')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return base64.b64encode(buffer.getvalue()).decode()


def replay(name, ein, identifier, selected_name, status):
    fixture = json.loads((Path(__file__).parent/'fixtures/al-large-grid.json').read_bytes())
    now = time.time()
    query = {'state':'AL','operation':'search','name':name}
    row = [selected_name, identifier, 'Active', '', '', '', '', '', '', '', '']
    evidence = dict(state='AL', query=query, complete=True, verification_pending=False,
                    headers=fixture['headers'], total=1, rows=[row])
    record = dict(state='AL', ein=ein, organization_name=name, issued=now, expires=now+45,
                  al_evidence_protocol='al-selected-capture-v1',
                  completed=[dict(query=query, evidence=evidence)])
    result = dict(state='AL', ein=ein, status=status, matched_registry_name=selected_name,
                  matched_registry_identifier=identifier, evidence_url='')
    original = dict(query=query, captured_at=now, source_url=fixture['source_url'],
                    public_text='Business Lookup Search Records: 1 to 1 of 1 '+selected_name+' '+identifier)
    return record, {'phase':'complete','result':result}, original


class SelectedCaptureTests(unittest.TestCase):
    def test_recovery(self):
        self.exercise(*replay('Northeast Hospital Corporation', '042121317', 'EC-1850',
                              'Northeast Hospital Corporation', 'Exempt'))

    def exercise(self, record, response, original):
        master = SignedContinuation()
        last = record['completed'][-1]
        with patch.object(snapshots, 'STORE', CaptureStore()):
            payload = dict(query_id='first', state_snapshot={**original,'image':image_bytes('')})
            self.assertEqual(snapshots.connector_archive(record,payload,last['query'],last['evidence']), 'blank_frame')
            retry = recovery.prepare(master, record, response)
            self.assertEqual(retry['phase'], 'capture_selected')
            self.assertEqual(retry['query'], last['query'])
            payload = dict(query_id=retry['query_id'], state_snapshot={**original,'image':image_bytes(original['public_text'])})
            self.assertEqual(recovery.complete_selected(master.record,{**payload,'query_id':'other'})[0],409)
            code, end = recovery.complete_selected(master.record, payload)
            self.assertEqual(code,200)
            out = end['result']
            self.assertTrue(out['evidence_url'].endswith('.pdf'))
            self.assertEqual(out['status'],response['result']['status'])
            self.assertEqual(out['matched_registry_identifier'],response['result']['matched_registry_identifier'])
            self.assertEqual(out['al_evidence_audit'],{'initial':'blank_frame','retry':'retained','linked':True})
            self.assertIs(recovery.prepare(master, record, end),end)
            for edits in ({'rows':[],'total':0},{'complete':False},{'rows':[['wrong','EC-777']]}):
                bad=copy.deepcopy(record)
                bad['completed'][-1]['evidence'].update(edits)
                self.assertIs(recovery.prepare(master,bad,response),response)
            for edits in ({'al_evidence_protocol':'al-final-empty-v1'},{'state':'NC'},{'completed':[]}):
                self.assertIs(recovery.prepare(master,{**record,**edits},response),response)
            self.assertEqual(recovery.prepare(master,{**record,'expires':time.time()},response)['phase'],'complete')
            wrong=copy.deepcopy(record)
            recovery.prepare(master,wrong,response)
            _,end=recovery.complete_selected(master.record,{**payload,'query_id':master.record['al_selected_capture']['query_id'],
                'state_snapshot':{**payload['state_snapshot'],'public_text':'different registry page'}})
            self.assertFalse(end['result']['evidence_url'])
            self.assertEqual(end['phase'],'complete')
