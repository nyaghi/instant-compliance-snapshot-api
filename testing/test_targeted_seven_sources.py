"""Original sources for the seven targeted outcomes; no fresh-live claims.

Mutation controls below are supplemental and never organization coverage.
"""
import ast
import base64
import copy
import hashlib
import io
import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from pypdf import PdfReader
import registry_snapshot_server as m
from deployment import ok_first_pass as ok, state_snapshots as ss

ROOT = Path(__file__).resolve().parents[1]
F = ROOT / 'testing/fixtures/targeted-seven-20261224'


def prior(name, path='registry_snapshot_server.py', module=m):
    source = subprocess.check_output(['git', 'show', '6821966:' + path], cwd=ROOT, env={k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}).decode('utf8')
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == name)
    namespace = dict(vars(module))
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'prior-ABF', 'exec'), namespace)
    return namespace[name]


def maine(ein, lookup=m.me_result_from_search, mutate=None):
    folder = F / 'ME' / ein
    worker = json.loads((folder / 'WORKER-RESULT.json').read_bytes())
    capture = json.loads((folder / 'original-source/CAPTURE.json').read_bytes())
    rows, raw = [], None
    for response in capture['requests']:
        if not response.get('body'):
            continue
        body = (folder / 'original-source' / response['body']).read_bytes()
        assert hashlib.sha256(body).hexdigest() == response['sha256']
        try:
            rows.extend(m.me_parse_search_rows(body.decode('utf8')))
        except ValueError:
            pass
        if 'ShowDetail.aspx' in response['url']:
            raw = body
    row = next(r for r in rows if r['number'] == worker['matched_registry_identifier'])
    assert raw
    if mutate:
        raw = mutate(raw)
    profile_file = folder / 'original-source' / ('profile-' + ein + '.json')
    profile = json.loads(profile_file.read_bytes()) if profile_file.exists() else {}
    class Reader:
        def open(self, *args, **kwargs):
            return io.BytesIO(raw)
    with patch.object(m, 'public_profile_for_ein', return_value=profile), patch.object(m, 'identity_source_result', side_effect=OSError('No additional source in this replay')):
        return lookup(m.checker.Organization(worker['organization_name'], ein), row, Reader(), True, '')


def nevada(folder):
    source = json.loads((F / 'NV' / folder / 'current-source.json').read_bytes())
    lines = [line.strip() for line in source['text'].splitlines() if line.strip()]
    # Transcribe the actual labeled DOM, without substituting source values.
    labels = ['Entity Name', 'Entity Number', 'NV Business ID', 'Entity Type', 'Entity Status',
              'Formation Date in Nevada', 'Annual Renewal Due Date/Expiration Date',
              'Solicits Charitable Contribution?', 'IRS Registered Name', 'Campaign Name', 'Domicile Name', 'FEIN', 'Jurisdiction']
    fields = {label: lines[lines.index(label) + 1] for label in labels}
    rows = [row for table in source['tables'] for row in table
            if len(row) == 5 and 'Exemption to Charitable Solicitation Statement' in row]
    assert len(rows) == 1 and '1 - 1 of 1 items' in source['text']
    history = dict(identifier=fields['Entity Number'], name=fields['Entity Name'],
                   headers=['Filed Date', 'Effective Date', 'Filing Number', 'Filing Type', 'No. of Pages'],
                   rows=rows, complete=True, total=1)
    return fields, history


def preserved_source_pages(pdf,originals):
 pages=[];pictures=[]
 def signature(page):
  content=page.get_contents()
  images=tuple(sorted(hashlib.sha256(image.indirect_reference.get_object().get_data()).hexdigest() for image in page.images))
  return (content.get_data() if content is not None else b'',images)
 for original in originals:
  if original.startswith(b'%PDF-'):
   page=PdfReader(io.BytesIO(original)).pages[0]
   pages.append(signature(page))
   pictures.extend(i.image.convert('RGB') for i in page.images)
  else:
   with Image.open(io.BytesIO(original)) as im:pictures.append(im.convert('RGB'))
 matches=[]
 for page in PdfReader(io.BytesIO(pdf)).pages:
  match=signature(page) in pages
  if not match:
   for image in page.images:
    image_object=image.indirect_reference.get_object()
    if '/DCTDecode' in str(image_object.get('/Filter')) and image_object.get_data() in originals:match=True;break
    actual=image.image.convert('RGB')
    if any(actual.size==p.size and actual.tobytes()==p.tobytes() for p in pictures):match=True;break
  matches.append(match)
 return bool(matches) and all(matches)

class MaineContinuation(unittest.TestCase):
    def test_four_original_failures_and_candidate_classifications(self):
        for ein in ['951985500', '232237932', '135661935', '810421425']:
            with self.subTest(ein=ein):
                old = maine(ein, prior('me_result_from_search'))
                self.assertEqual(prior('true_status_from_body')(old, old._cc_detail_body), 'Delinquent')
                candidate = maine(ein)
                self.assertEqual(m.true_status_from_body(candidate, candidate._cc_detail_body), 'Pending')
                self.assertTrue(candidate.success)
                self.assertFalse(candidate.computed_due_date)
                self.assertIn('No next filing deadline has been verified', candidate.source_note)
                self.assertNotIn('Delinquent', m.comments_for_result_base(candidate, candidate._cc_detail_body, 'Pending'))

    def test_adverse_selected_standing_does_not_inherit_title_five_continuation(self):
        # Supplemental mutation of AARP's original HTML; not another organization.
        for status in ['Failed to Renew', 'Revoked', 'Expired']:
            with self.subTest(status=status):
                candidate = maine('951985500', mutate=lambda raw: raw.replace(b'Active', status.encode()))
                self.assertNotEqual(getattr(candidate, 'reason_code', ''), 'ME_RENEWAL_PENDING_DETERMINATION')
                self.assertNotEqual(m.true_status_from_body(candidate, candidate._cc_detail_body), 'Pending')


class NevadaExpiredExemption(unittest.TestCase):
    def test_three_independent_original_histories_reproduce_then_classify(self):
        for folder in ['730579298', 'virginia-exemption', 'lynchburg-exemption']:
            with self.subTest(folder=folder), patch.object(m, 'trial_identity', return_value=True):
                fields, history = nevada(folder)
                row = m.nv_charity_detail_evidence(fields, fields['Entity Number'])
                with self.assertRaisesRegex(ValueError, 'exemption standing'):
                    prior('nv_charity_filings_evidence')(row, history)
                result = m.nv_charity_filings_evidence(row, history)
                self.assertEqual(result['status'], 'Delinquent')
                self.assertEqual(result['raw_status'], fields['Entity Status'])
                self.assertEqual(result['solicitation_exemption_filed'].strftime('%m/%d/%Y'), history['rows'][0][0])
                self.assertIn('historical declaration does not establish a current exemption', result['date_evidence_note'])

    def test_source_identity_history_and_date_safeguards_remain(self):
        fields, history = nevada('730579298')
        row = m.nv_charity_detail_evidence(fields, fields['Entity Number'])
        for changes in [{'complete': False}, {'total': 2}, {'identifier': 'E00000002026-0'},
                        {'name': 'Unrelated institution'}, {'rows': [], 'total': 0}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                m.nv_charity_filings_evidence(row, {**history, **changes})
        for changes in [{'raw_status': 'Registered'}, {'expiration': None}, {'raw_status': 'Revoked'}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                m.nv_charity_filings_evidence({**row, **changes}, history)


class OklahomaBlockedCertificate(unittest.TestCase):
    def test_actual_competing_filings_keep_both_originals_and_signed_decisions(self):
        packets = json.loads((F / 'ok-tulsa-original-packets.json').read_bytes())
        start = next(x['packet'] for x in packets if x['packet']['request']['action'] == 'ok-first-start')
        scope = {**start['public_scope'], 'owner': ['offline-targeted-qa', 'offline-device']}
        failed = [x['packet'] for x in packets if x['packet'].get('response', {}).get('reason_code') == 'OK_CERTIFICATE_READ_INCOMPLETE']
        self.assertEqual(len(failed), 3)
        old_helper = prior('incomplete_identity', 'deployment/ok_first_pass.py', ok)
        with tempfile.TemporaryDirectory() as directory, patch.object(m, 'NY_CONNECTOR_SIGNING_KEY', 'isolated-targeted-regression-' * 3), patch.object(m, 'trial_identity', return_value={'permanent_staging': True}), patch.object(m, 'log_event'), patch.object(m, 'identity_fetch', side_effect=OSError('No independently captured auxiliary response')), patch.object(socket.socket, 'connect', side_effect=AssertionError('Offline source replay')), patch.dict(os.environ, {'CC_OK_SOURCE_PUBLIC_KEYS': ' '.join(start['response']['source_keys'])}):
            store = ss.SQLiteStore(str(Path(directory) / 'sources.sqlite'))
            override = ss.STORE_OVERRIDE.set(store)
            try:
                for packet in failed:
                    outcome = packet['request']['outcome']
                    details = outcome['candidate_details']
                    self.assertEqual({d['identifier'] for d in details}, {'4300600034', '4312962630'})
                    error = ok.ok_verified_filing.CertificateUnavailable('Oklahoma returned HTTP 403 for the linked certificate.')
                    before = old_helper(scope, details[0], error)
                    self.assertNotIn('identity_review', before)
                    with patch.object(ok.ok_verified_filing, 'filing_tax_id', side_effect=error):
                        with self.assertRaises(ok.FilingIdentityReview) as raised:
                            ok.finish(m, scope, outcome, store=store)
                    result = ok.review_choices(m, scope, outcome, raised.exception, store=store)
                    cards = result['identity_review']['candidates']
                    self.assertEqual({c['identifier'] for c in cards}, {d['identifier'] for d in details})
                    self.assertLessEqual(len(cards), 3)
                    for card in cards:
                        self.assertTrue(card['evidence_url'].startswith('/state-snapshots/'))
                        detail = next(d for d in details if d['identifier'] == card['identifier'])
                        metadata, pdf = ss.saved_pdf(card['evidence_url'].rsplit('/', 1)[-1][:-4], store)
                        originals = [base64.b64decode(detail['image'])] + [base64.b64decode(o['base64']) for o in detail.get('source_originals', [])]
                        self.assertEqual(metadata['identifier'], card['identifier'])
                        self.assertTrue(preserved_source_pages(pdf, originals))
                        self.assertTrue(pdf.startswith(b'%PDF'))
                        payload = dict(state='OK', ein=scope['ein'], token=result['identity_review']['token'], candidate_id=card['id'])
                        accepted = m.resolve_identity_review({**payload, 'action': 'accept'}, '', '')
                        self.assertEqual(accepted['evidence_url'], card['evidence_url'])
                        if not detail.get('source_originals'):
                            self.assertEqual(accepted['status'], 'Unable to Confirm')
                            self.assertFalse(accepted.get('computed_due_date'))
                        rejected = m.resolve_identity_review({**payload, 'action': 'reject'}, '', '')
                        self.assertNotEqual(rejected['status'], 'Not Registered')
                        cleared = m.resolve_identity_review({**payload, 'action': 'clear', 'token': accepted['identity_review']['token']}, '', '')
                        self.assertFalse(any(c['decision'] for c in cleared['identity_review']['candidates']))
            finally:
                ss.STORE_OVERRIDE.reset(override)


if __name__ == '__main__':
    unittest.main()
