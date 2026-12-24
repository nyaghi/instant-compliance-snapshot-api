"""Two additional original organizations; synthetic controls are not coverage."""
import ast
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
import unittest
from unittest.mock import patch
from pypdf import PdfReader
import registry_snapshot_server as master
from deployment import ok_first_pass as ok, ok_verified_filing as filing, state_snapshots as ss

ROOT = Path(__file__).parent/'fixtures/ok-layout-20261224'


def source(filename='city-hope-original.json'):
    raw = (ROOT/filename).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == json.loads((ROOT/'PROVENANCE.json').read_bytes())['files'][filename]
    return json.loads(raw)


def prior_reader():
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
    code = subprocess.check_output(['git', 'show', 'dfa2b2f:deployment/ok_verified_filing.py'], env=env).decode()
    node = next(n for n in ast.parse(code).body if isinstance(n, ast.FunctionDef) and n.name == 'filing_tax_id')
    namespace = dict(vars(filing))
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'prior-ABJ', 'exec'), namespace)
    return namespace['filing_tax_id']


class OriginalControlSheet(unittest.TestCase):
    def test_original_sudan_reversed_control_pages_and_complete_expired_path(self):
        packet = source('sudan-original.json')
        scope = dict(packet['scope'], owner=['offline-source', 'offline'])
        detail = packet['outcome']['detail']
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'CC_OK_SOURCE_PUBLIC_KEYS':' '.join(packet['source_keys'])}), \
                patch.object(master, 'identity_fetch', side_effect=OSError('No auxiliary transport in offline replay')), \
                patch.object(socket.socket, 'connect', side_effect=AssertionError('Offline source replay')):
            # Actual QN20 precedes QN13 here; the consultant named in QN20
            # must never be mistaken for the charity printed above the table.
            self.assertEqual(filing.filing_tax_id(master, detail, time.monotonic()+22, scope=scope,
                                                 control_headers=True),
                             ('522148976', 'document 73978050002 pages 4, 5'))
            store = ss.SQLiteStore(str(Path(temp)/'source.sqlite'))
            result = ok.finish(master, scope, packet['outcome'], store=store)
            self.assertEqual(result['status'], 'Delinquent')
            self.assertEqual(result['computed_due_date'], '2026-12-05')
            self.assertEqual(result['matched_registry_identifier'], '4312382012')
            meta, pdf = ss.saved_pdf(result['evidence_url'].split('/')[-1][:-4], store)
            self.assertEqual(meta['ein'], '522148976')
            rendered = PdfReader(io.BytesIO(pdf))
            import base64
            original = PdfReader(io.BytesIO(base64.b64decode(detail['source_originals'][0]['base64'])))
            self.assertEqual(rendered.pages[1].get_contents().get_data(), original.pages[0].get_contents().get_data())

    def test_original_city_pages_prior_failure_and_complete_candidate_path(self):
        packet = source()
        scope = dict(packet['scope'], owner=['offline-source', 'offline'])
        detail = next(d for d in packet['outcome']['candidate_details'] if d['identifier'] == '4300595198')
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'CC_OK_SOURCE_PUBLIC_KEYS':' '.join(packet['source_keys'])}), \
                patch.object(master, 'identity_fetch', side_effect=OSError('No auxiliary transport in offline replay')), \
                patch.object(socket.socket, 'connect', side_effect=AssertionError('Offline source replay')):
            self.assertEqual(prior_reader()(master, detail, time.monotonic()+22, scope=scope, control_headers=True), (None, ''))
            store = ss.SQLiteStore(str(Path(temp)/'source.sqlite'))
            result = ok.finish(master, scope, packet['outcome'], store=store)
            self.assertEqual(result['status'], 'Upcoming Filing')
            self.assertEqual(result['computed_due_date'], '2027-04-02')
            self.assertEqual(result['matched_registry_identifier'], '4300595198')
            self.assertIn('pages 6, 7', result['comments'])
            meta, pdf = ss.saved_pdf(result['evidence_url'].split('/')[-1][:-4], store)
            self.assertEqual(meta['ein'], '953435919')
            rendered = PdfReader(io.BytesIO(pdf))
            import base64
            original = PdfReader(io.BytesIO(base64.b64decode(detail['source_originals'][0]['base64'])))
            self.assertEqual(len(rendered.pages), 4)
            for output_index, original_index in [(1,0),(2,5),(3,6)]:
                self.assertEqual(rendered.pages[output_index].get_contents().get_data(), original.pages[original_index].get_contents().get_data())

    def test_supplemental_name_field_cannot_replace_template_identity_anchors(self):
        # Supplemental OCR transcriptions only, never new organization evidence.
        def word(text,x,y,w=200,h=20,confidence=.99):
            return ([[x,y],[x+w,y],[x+w,y+h],[x,y+h]],text,confidence)
        lines = [word('Control Sheet',50,25),word('URS Compliance Services, LLC',300,25),
                 word('STATEMENT QN20: Professional Fundraisers/Consultants/Commercial Co-Venturers',50,70,800),
                 word('95-3435919',750,25,150)]
        good = [word('CITY OF HOPE',0,0)]
        read = lambda rows, names: filing.control_sheet_tax_id(rows,'CITY OF HOPE',1200,1600,name_lines=names)
        self.assertEqual(read(lines,good),'953435919')
        self.assertIsNone(read(lines,[]))
        self.assertIsNone(read(lines,[word('CITY OF HOPE',0,0,confidence=.89)]))
        self.assertIsNone(read(lines,[word('OTHER CHARITY',0,0)]))
        self.assertIsNone(read(lines,good+good))
        for index in (0,1,2,3):
            self.assertIsNone(read(lines[:index]+lines[index+1:],good))
        self.assertIsNone(read(lines+[word('11-1111111',750,25,150)],good))

    def test_supplemental_changed_signed_original_cannot_supply_identity(self):
        packet = source()
        detail = copy.deepcopy(next(d for d in packet['outcome']['candidate_details'] if d['identifier']=='4300595198'))
        detail['source_originals'][0]['base64'] = detail['source_originals'][0]['base64'][:-8] + 'AAAAAAAA'
        with patch.dict(os.environ,{'CC_OK_SOURCE_PUBLIC_KEYS':' '.join(packet['source_keys'])}):
            self.assertIsNone(filing.verified_original(detail,packet['scope'],'75829430002'))


if __name__ == '__main__':
    unittest.main()
