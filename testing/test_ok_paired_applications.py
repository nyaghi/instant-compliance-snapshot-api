"""Actual paired source packets; identity mutations below are supplemental only."""
import ast
import base64
import copy
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from pypdf import PdfReader
import registry_snapshot_server as master
from deployment import ok_verified_filing as ok, state_snapshots as ss

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / 'testing/fixtures/ok-paired-applications-20261226'


def fingerprint(page):
    content = page.get_contents()
    images = tuple(sorted(hashlib.sha256(i.indirect_reference.get_object().get_data()).hexdigest()
                          for i in page.images))
    return content.get_data() if content else b'', images


class PairedApplications(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((FIX/'manifest.json').read_bytes())
        source = subprocess.check_output(['git', 'show',
            '4f6637550971aed9a16f2fbcf7053dee2e9d4da7:deployment/ok_verified_filing.py'], cwd=ROOT).decode()
        node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == 'recover')
        env = dict(vars(ok))
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<deployed-ABY-recover>', 'exec'), env)
        cls.prior = staticmethod(env['recover'])

    def inputs(self, case):
        detail = copy.deepcopy(case['detail'])
        raw = (FIX/case['image']).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), case['image_sha256'])
        detail['image'] = base64.b64encode(raw).decode()
        scope = dict(id='local-actual-packet-replay', name=case['name'], ein=case['ein'],
                     kind='ok-first-pass-v1', identifier=detail['identifier'],
                     verified_record_name=detail['name'])
        documents = {}
        for item in case['documents']:
            raw = (FIX/item['file']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), item['sha256'])
            documents[item['document']] = raw
        return scope, detail, documents

    def test_two_current_real_failures_prior_and_candidate_original_pages(self):
        for case in self.manifest['cases']:
            with self.subTest(ein=case['ein']), tempfile.TemporaryDirectory() as folder:
                scope, detail, documents = self.inputs(case)
                store = ss.SQLiteStore(str(Path(folder)/'evidence.sqlite'))
                before = self.prior(master, scope, detail, fetch=documents.__getitem__, store=store)
                self.assertEqual(before['reason_code'], 'OK_FILING_PERIOD_REVIEW')
                self.assertFalse(before['success'])
                after = ok.recover(master, scope, detail, fetch=documents.__getitem__, store=store)
                self.assertEqual(after['reason_code'], 'OK_VERIFIED_CERTIFICATE')
                self.assertTrue(after['success'])
                self.assertEqual(after['computed_due_date'], case['due'])
                self.assertIn(case['selected_document'], after['raw_status_text'])
                self.assertIn('Both original certificates and application identity pages', after['comments'])
                _, saved = ss.saved_pdf(Path(after['evidence_url']).stem, store)
                archived = [fingerprint(p) for p in PdfReader(io.BytesIO(saved)).pages]
                for raw in documents.values():
                    for page in list(PdfReader(io.BytesIO(raw)).pages)[:2]:
                        self.assertIn(fingerprint(page), archived)

    def test_third_real_historical_application_format_not_current_status(self):
        case = self.manifest['historical']
        actual = {}
        for item in case['documents']:
            raw = (FIX/item['file']).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), item['sha256'])
            actual[item['document']] = ok.registration_application_identity(master,
                PdfReader(io.BytesIO(raw)), case['identifier'], item['document'], time.monotonic()+20)
        self.assertEqual(actual[case['matched_document']]['ein'], case['ein'])
        self.assertTrue(master.ok_certificate_name_matches(
            actual[case['matched_document']]['name'], case['name']))
        self.assertEqual(actual[case['foreign_document']]['name'], case['foreign_name'])
        self.assertIsNone(actual[case['foreign_document']]['ein'])
        self.assertTrue(case['current_status_not_inferred_from_historical_pair'])

    def test_ambiguous_identities_and_deadline_never_choose_a_date(self):
        # Supplemental mutations of identity-reader output; zero organization credit.
        case = self.manifest['cases'][0]
        scope, detail, documents = self.inputs(case)
        own = dict(name=detail['name'], ein=scope['ein'], page=1)
        for applications in [[None, own], [own, own],
                             [own, dict(name=detail['name'], ein=None, page=1)],
                             [own, dict(name='American Civil Liberties Union, Inc.', ein=None, page=1)],
                             [own, dict(name='Unrelated Registry Organization', ein=None, page=1)],
                             [dict(own, ein='999999999'), dict(own, ein='888888888')]]:
            with self.subTest(applications=applications), tempfile.TemporaryDirectory() as folder:
                store = ss.SQLiteStore(str(Path(folder)/'evidence.sqlite'))
                with patch.object(master, 'ok_certificate_expiration', side_effect=[
                        (date(2027,8,18), 'original one'),
                        (date(2028,8,18), 'original two')]), \
                     patch.object(ok, 'registration_application_identity', side_effect=applications):
                    result = ok.recover(master, scope, detail, fetch=documents.__getitem__, store=store)
                self.assertFalse(result['success'])
                self.assertEqual(result['reason_code'], 'OK_FILING_PERIOD_REVIEW')
                self.assertNotIn('computed_due_date', result)
        self.assertIsNone(ok.registration_application_identity(master,
            PdfReader(io.BytesIO(next(iter(documents.values())))), detail['identifier'],
            case['documents'][0]['document'], time.monotonic()-1))


if __name__ == '__main__':
    unittest.main()
