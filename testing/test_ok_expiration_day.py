"""Expiration-day controls. Generated documents are supplemental, not real-org coverage."""
import io
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import registry_snapshot_server as master
from deployment import ok_verified_filing as ok
from deployment.state_snapshots import SQLiteStore, saved_pdf
from testing.test_ok_verified_filing import case, certificate

ASOF = date(2026, 12, 22)
FIXTURE = Path(__file__).parent / 'fixtures/ok-expiration-day-20261222/74201320002.pdf'


class Day(date):
    @classmethod
    def today(cls):
        return ASOF


class ExpirationDay(unittest.TestCase):
    def recover(self, status, due, *, raw=None, name='Supplemental Registry Charity'):
        scope, detail = case(name, '123456789')
        scope['kind'] = 'ok-first-pass-v1'
        detail['status'] = status
        raw = raw if raw is not None else certificate(name, due.strftime('%B %d, %Y'))
        detail['rows'][0]['pages'] = str(len(ok.PdfReader(io.BytesIO(raw)).pages))
        calendar = master.status_from_calendar_date
        licensed = master.licensed_charity_status
        with tempfile.TemporaryDirectory() as tmp, patch.object(ok, 'date', Day), \
                patch.object(master, 'status_from_calendar_date', side_effect=lambda d, **kw: calendar(d, today=ASOF)), \
                patch.object(master, 'licensed_charity_status', side_effect=lambda s, d, **kw: licensed(s, d, today=ASOF)):
            store = SQLiteStore(str(Path(tmp)/'evidence.sqlite'))
            result = ok.recover(master, scope, detail, fetch=lambda _:raw, store=store)
            _, archived = saved_pdf(Path(result['evidence_url']).stem, store)
            self.assertTrue(archived.startswith(b'%PDF-'))
            self.assertEqual(result['computed_due_date'], due.isoformat())
            return result

    def test_explicit_expired_on_expiration_day_is_delinquent_with_original_evidence(self):
        r = self.recover('Expired', ASOF)
        self.assertEqual(r['status'], 'Delinquent')
        self.assertTrue(r['success'])
        self.assertIn('already reports Expired', r['comments'])
        self.assertEqual(r['evidence_capture'], 'captured')

    def test_active_and_in_existence_on_expiration_day_remain_upcoming(self):
        for status in ('Active', 'In Existence'):
            with self.subTest(status=status):
                r = self.recover(status, ASOF)
                self.assertEqual(r['status'], 'Upcoming Filing')
                self.assertNotIn('already reports Expired', r['comments'])

    def test_expired_with_a_future_certificate_still_requires_review(self):
        for days in (1, 30, 365):
            with self.subTest(days=days), self.assertRaisesRegex(ValueError, 'conflicting dates'):
                self.recover('Expired', ASOF+timedelta(days=days))

    def test_expired_past_date_stays_delinquent(self):
        for days in (1, 30, 365):
            with self.subTest(days=days):
                self.assertEqual(self.recover('Expired', ASOF-timedelta(days=days))['status'], 'Delinquent')

    def test_future_current_and_upcoming_boundaries_are_unchanged(self):
        self.assertEqual(self.recover('In Existence', ASOF+timedelta(days=1))['status'], 'Upcoming Filing')
        self.assertEqual(self.recover('In Existence', ASOF+timedelta(days=365))['status'], 'Current')

    def test_wrong_certificate_identity_is_rejected_on_expiration_day(self):
        with self.assertRaises(ValueError):
            self.recover('Expired', ASOF, raw=certificate('Different Registry Charity', ASOF.strftime('%B %d, %Y')))

    def test_reported_certificate_original_pixels_confirm_the_boundary(self):
        # Exact original four-page public filing. The surrounding record and
        # frozen-day harness remain supplemental controls, not a newly captured
        # or counted organization/source-search case.
        r = self.recover('Expired', ASOF, raw=FIXTURE.read_bytes(), name='PARTNERSHIP FOR CIVIL JUSTICE FUND')
        self.assertEqual(r['status'], 'Delinquent')
        self.assertIn('2026-12-22', r['raw_status_text'])


if __name__ == '__main__':
    unittest.main()
