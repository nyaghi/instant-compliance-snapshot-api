"""One original BOSS/CO/IRS regression and separate synthetic guard controls."""
import copy
import base64
import hashlib
import io
import json
import socket
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfReader

import registry_snapshot_server as m
from deployment import dc_boss_discovery as d
from deployment import dc_boss_evidence, state_snapshots as snapshots


FIXTURE = Path(__file__).parent / 'fixtures/dc-city-line-stetson-20261228'


class CorroboratedCityLine(unittest.TestCase):
    def replay(self, provider_change=None, capture_original=False):
        original = json.loads((FIXTURE / 'boss-search-detail.json').read_text(encoding='utf8'))
        search, detail = original['dc-boss-search'], original['dc-boss-finish']
        request = search['request']
        scope = dict(kind=d.KIND, id=request['run_id'], ein=request['ein'],
                     name=request['name'], alternate_names=[], terms=request['terms'],
                     issued=request['issued_at'], source_expires=request['expires_at'],
                     expires=request['issued_at'] + d.TOKEN_SECONDS,
                     owner=['local@example.test', 'offline-only'], version=m.APP_VERSION)
        raw = (FIXTURE / 'colorado.json').read_bytes()
        provenance = json.loads((FIXTURE / 'PROVENANCE.json').read_text(encoding='utf8'))
        self.assertEqual(hashlib.sha256(raw).hexdigest(), provenance['colorado.json']['sha256'])
        with ExitStack() as stack:
            stack.enter_context(patch.object(socket.socket, 'connect', side_effect=AssertionError('Offline replay')))
            stack.enter_context(patch.object(m, 'identity_fetch', return_value=raw))
            co = m.identity_co_names(scope['ein'], time.monotonic() + 5)
            if provider_change:
                co = copy.deepcopy(co)
                for record in co['organization_records']:
                    record.update(provider_change)

            def source(state, ein, deadline, *args, **kwargs):
                if state == 'CO' and ein == scope['ein']:
                    return co
                raise OSError('No captured provider response')

            stack.enter_context(patch.object(m, 'identity_source_result', side_effect=source))
            stack.enter_context(patch.object(m, 'public_profile_for_ein', return_value=json.loads(
                (FIXTURE / 'irs.json').read_text(encoding='utf8'))))
            stack.enter_context(patch.object(m, 'NY_CONNECTOR_SIGNING_KEY', 'offline-regression-key-not-valid-in-deployment' * 2))
            stack.enter_context(patch.object(time, 'time', return_value=detail['details'][0]['observed_at'] + 1))
            receipts, targets = d.searches(scope, search, master=m)
            scope.update(receipts=receipts, targets=targets)
            details = d.completed_details(scope, detail)
            result = d.interpret(m, scope, details, include_records=True)
            if capture_original:
                pdf = (FIXTURE / 'original-boss.pdf').read_bytes()
                self.assertEqual(hashlib.sha256(pdf).hexdigest(), provenance['original-boss.pdf']['sha256'])
                original_image = PdfReader(io.BytesIO(pdf)).pages[0].images[0]
                raw = original_image.indirect_reference.get_object().get_data()
                self.assertTrue(raw.startswith(b'\xff\xd8'))
                with tempfile.TemporaryDirectory() as folder:
                    store = snapshots.SQLiteStore(Path(folder) / 'local.sqlite')
                    finished = d.finish(m, scope, detail, store=store)
                    self.assertEqual(finished['phase'], 'capture')
                    capture_scope = m.identity_review_unpack(finished['token'], *scope['owner'])
                    request = finished['requests'][0]
                    source = detail['details'][0]
                    # Original source fields/pixels; timestamp is a controlled
                    # local transport binding, never a new live source capture.
                    payload = dict(ok=True, request=request, url=source['url'],
                                   public_text=source['public_text'], captured_at=time.time(),
                                   source_fields=dc_boss_evidence.fields(source['url'], source['public_text'], request),
                                   image=base64.b64encode(raw).decode('ascii'))
                    captured = d.capture(m, capture_scope, [payload], store=store)
                    self.assertEqual(captured['status'], 'Current')
                    self.assertEqual(captured['evidence_capture'], 'captured')
                    ident = captured['evidence_url'].rsplit('/', 1)[-1][:-4]
                    _, regenerated = snapshots.saved_pdf(ident, store)
                    saved_image = PdfReader(io.BytesIO(regenerated)).pages[0].images[0]
                    self.assertEqual(saved_image.indirect_reference.get_object().get_data(), raw)
            return result

    def test_original_source_city_in_second_line_requires_independent_full_office(self):
        result, records, review = self.replay()
        self.assertEqual(result['status'], 'Current')
        self.assertEqual(result['matched_registry_identifier'], '400219000632')
        self.assertIsNone(review)
        self.assertEqual(records[0]['street'], '421 North Woodland BLVD DeLand')
        self.assertEqual(records[0]['_dc_source_address']['city'], 'Volusia')
        self.assertIn('second address line', records[0]['address_evidence']['basis'])

    def test_synthetic_wrong_or_incomplete_office_proof_cannot_resolve_the_real_conflict(self):
        # Mutations are adverse controls, never additional evidenced organizations.
        for changed in [dict(ein='999999999'), dict(address_role='registered_agent'),
                        dict(street='422 NORTH WOODLAND BOULEVARD'), dict(state='GA'),
                        dict(postal_code='32724'), dict(city='Orlando'), dict(street=''),
                        dict(names=['Unrelated University'])]:
            with self.subTest(changed=changed):
                result, _, review = self.replay(changed)
                self.assertEqual(result['status'], 'Unable to Confirm')
                self.assertIsNotNone(review)
                self.assertFalse(result.get('matched_registry_identifier'))

    def test_corrected_selection_archives_the_original_pixels_with_local_transport_binding(self):
        self.replay(capture_original=True)

    def test_synthetic_units_partial_names_and_other_state_records_are_not_city_lines(self):
        _, records, _ = self.replay()
        org = m.checker.Organization('Stetson University, Inc.', '590624416')
        row = records[0]
        office = row['address_evidence']['cross_state_records'][0]
        self.assertTrue(m.dc_corroborated_city_line(org, row, office))
        for value in ['STE 100', 'Suite Alpha', 'BLDG', 'Floor One', 'Box Alpha', '100', 'DeLand 100']:
            modified = copy.deepcopy(row)
            modified['_dc_source_address']['streetAddress2'] = value
            modified['street'] = modified['_dc_source_address']['streetAddress1'] + ' ' + value
            with self.subTest(second_line=value):
                self.assertFalse(m.dc_corroborated_city_line(org, modified, dict(office, city=value)))
        for changes in [dict(name='Stetson'), dict(match={'decision': 'possible'}), dict(_dc_source_address=None)]:
            self.assertFalse(m.dc_corroborated_city_line(org, dict(row, **changes), office))


if __name__ == '__main__':
    unittest.main()
