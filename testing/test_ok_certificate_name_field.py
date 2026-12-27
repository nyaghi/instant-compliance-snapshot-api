"""Unmodified actual certificates: native single/wrapped name fields and dates."""
import ast
from datetime import date
import hashlib
import json
from pathlib import Path
import subprocess
import time
import unittest
import registry_snapshot_server as m

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'testing/fixtures/ok-certificate-name-field-20261227'

class CertificateNameField(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases=json.loads((FIX/'manifest.json').read_bytes())['cases']
        source=subprocess.check_output(['git','show','f893984f5d109cab54c760af1b5d77f10e7b1d09:registry_snapshot_server.py'],cwd=ROOT).decode('utf8')
        node=next(n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)and n.name=='ok_certificate_expiration')
        env=dict(vars(m))
        exec(compile(ast.Module(body=[node],type_ignores=[]),'<deployed-ABZ-certificate-reader>','exec'),env)
        cls.prior=staticmethod(env['ok_certificate_expiration'])

    def test_real_single_and_wrapped_name_failures_and_working_dates(self):
        self.assertEqual(len({c['ein']for c in self.cases}),len(self.cases))
        for c in self.cases:
            with self.subTest(document=c['document']):
                raw=(FIX/(c['document']+'.pdf')).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(),c['sha256'])
                before,_=self.prior(raw,c['name'],first_page_only=True,deadline=time.monotonic()+20)
                self.assertEqual(before,date.fromisoformat(c['due'])if c['prior_reads_date']else None)
                after,_=m.ok_certificate_expiration(raw,c['name'],first_page_only=True,deadline=time.monotonic()+20)
                self.assertEqual(after,date.fromisoformat(c['due']))

    def test_wrong_identity_and_expired_allowance_remain_unconfirmed(self):
        # Synthetic expected-name/deadline controls; zero source coverage credit.
        c=self.cases[0];raw=(FIX/(c['document']+'.pdf')).read_bytes()
        due,_=m.ok_certificate_expiration(raw,'Unrelated Organization',first_page_only=True,deadline=time.monotonic()+20)
        self.assertIsNone(due)
        due,_=m.ok_certificate_expiration(raw,c['name'],first_page_only=True,deadline=time.monotonic()-1)
        self.assertIsNone(due)

if __name__=='__main__':unittest.main()
