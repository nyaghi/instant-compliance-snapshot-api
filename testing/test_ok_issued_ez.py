"""Real issued EZ packets; source PDFs and native details are unchanged.

These integration regressions complement the distinct-organization qualification
cohort. Rebuilt local run envelopes are not fresh live connector observations.
"""
import base64
import hashlib
import json
import os
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_first_pass, ok_verified_filing as ok, state_snapshots

ROOT = Path(__file__).with_name('fixtures') / 'ok-issued-ez-20261228'
CASES = json.loads((ROOT / 'CASES.json').read_bytes())


class IssuedEZ(unittest.TestCase):
    def detail(self, case):
        return dict(identifier=case['identifier'], name=case['name'],
                    url=case['source_url'], status='Expired', rows=[case['row']],
                    image=base64.b64encode((ROOT / case['detail_image']).read_bytes()).decode())

    def test_real_issued_packets_follow_the_normal_finish_and_archive_path(self):
        for case in CASES:
            with self.subTest(document=case['document']), tempfile.TemporaryDirectory() as folder:
                raw = (ROOT / case['original']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), case['original_sha256'])
                detail = self.detail(case)
                # The per-document integration scope carries the actual legal
                # name/EIN and a rebuilt local clock; no source fields are renamed.
                scope = dict(kind='ok-first-pass-v1', id='local-ez-' + case['document'],
                             ein=case['ein'], name=case['name'], identifier='',
                             terms=[case['name']], alternate_names=[], issued=time.time(),
                             first_page_limit=3)
                outcome = dict(phase='detail', detail=detail, receipts=[dict(
                    term=case['name'], phase='rows', paged=False, assisted=False,
                    rows=[dict(id=case['identifier'], name=case['name'])])])
                store = state_snapshots.SQLiteStore(str(Path(folder) / 'source.sqlite'))
                # Rebuild only the local witness envelope. Actual document,
                # history, name, filing and source pixels remain unchanged.
                from cryptography.hazmat.primitives import hashes, serialization
                from cryptography.hazmat.primitives.asymmetric import ec, utils
                private = ec.generate_private_key(ec.SECP256R1())
                key = base64.b64encode(private.public_key().public_bytes(
                    serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)).decode()
                fields = ['ok-source-v1', scope['id'], scope['ein'], detail['identifier'],
                          detail['url'], detail['name'], detail['status'], '', '',
                          [[case['row'][k] for k in ('document', 'type', 'date', 'pages')]],
                          case['document'], hashlib.sha256(raw).hexdigest()]
                encoded = json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()
                r, s = utils.decode_dss_signature(private.sign(encoded, ec.ECDSA(hashes.SHA256())))
                detail['source_originals'] = [dict(document=case['document'], key=key,
                    signature=base64.b64encode(r.to_bytes(32, 'big') + s.to_bytes(32, 'big')).decode(),
                    base64=base64.b64encode(raw).decode())]
                with patch.object(socket.socket, 'connect', side_effect=AssertionError('Offline replay')), \
                     patch.dict(os.environ, {'CC_OK_SOURCE_PUBLIC_KEYS': key}), \
                     patch.object(ok, 'public_document', side_effect=AssertionError('Original witness must be used')), \
                     patch.object(master, 'trial_identity', return_value={'permanent_staging': True}), \
                     patch.object(master, 'log_event'):
                    result = ok_first_pass.finish(master, scope, outcome, store=store)
                self.assertEqual(result['reason_code'], 'OK_VERIFIED_CERTIFICATE')
                self.assertEqual(result['status'], 'Delinquent')
                self.assertEqual(result['computed_due_date'], case['due'])
                self.assertEqual(result['matched_registry_identifier'], case['identifier'])
                ident = Path(result['evidence_url']).stem
                _, pdf = state_snapshots.saved_pdf(ident, store)
                parsed = ok.PdfReader(__import__('io').BytesIO(pdf))
                self.assertEqual(len(parsed.pages), 2)
                original = ok.PdfReader(__import__('io').BytesIO(raw)).pages[0]
                self.assertEqual(parsed.pages[-1].get_contents().get_data(), original.get_contents().get_data())

    def test_ez_is_only_eligible_for_inspection_never_proof_of_issuance(self):
        case = CASES[0]
        scope = dict(kind='ok-first-pass-v1', id='local-ez-unavailable',
                     name=case['name'], ein=case['ein'], identifier=case['identifier'])
        detail = self.detail(case)
        self.assertEqual(ok.certificate_document(detail['rows'])['document'], case['document'])
        with tempfile.TemporaryDirectory() as folder:
            store = state_snapshots.SQLiteStore(str(Path(folder) / 'source.sqlite'))
            def blocked(_):
                raise ok.CertificateUnavailable('Captured transport unavailable')
            result = ok.recover(master, scope, detail, fetch=blocked, store=store)
            self.assertFalse(result['success'])
            self.assertEqual(result['reason_code'], 'OK_CERTIFICATE_READ_INCOMPLETE')
            self.assertNotIn('computed_due_date', result)
            self.assertTrue(result['evidence_url'])
            with self.assertRaisesRegex(ValueError, 'tax ID'):
                ok.recover(master, scope, dict(detail, ein='000000000'), fetch=blocked, store=store)
        # Later controlling events cannot be bypassed by the old EZ certificate.
        newer = dict(document='1', type='Notice of Cancellation', date='January 5, 2024', pages='1')
        with self.assertRaisesRegex(ValueError, 'latest filing'):
            ok.certificate_document([case['row'], newer])
        with self.assertRaisesRegex(ValueError, 'competing'):
            ok.certificate_document([case['row'], dict(case['row'], document='2')])
