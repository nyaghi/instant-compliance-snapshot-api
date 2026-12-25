import copy,hashlib,json,unittest
from pathlib import Path
from deployment import source_availability
from testing.test_post100_source_contracts import FIXTURES,prior_function

class RecordedPennsylvaniaTransport(unittest.TestCase):
    def test_two_historical_independently_recorded_search_timeouts(self):
        root = Path(__file__).parent / 'fixtures/post100-pa-denial-20261225'
        receipts = json.loads((root / 'historical-transport-receipts.json').read_bytes())
        self.assertEqual(len({r['ein'] for r in receipts}), 2)
        old = prior_function('deployment/source_availability.py', 'classify', vars(source_availability))
        for receipt in receipts:
            with self.subTest(ein=receipt['ein']):
                raw = (root / receipt['file']).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), receipt['sha256'])
                row = json.loads(raw)
                self.assertEqual(row['ein'].replace('-', ''), receipt['ein'])
                self.assertIsNone(old(row))
                result = source_availability.apply(copy.deepcopy(row))
                self.assertEqual(result['source_availability']['signal'], 'PA_SOURCE_TRANSPORT_FAILED')
                self.assertEqual(result['status'], 'Site Not Reachable')
                for changed in [dict(error=''), dict(source_url='https://unrelated.example/'),
                                dict(confirmation_required=True), dict(state='NC')]:
                    self.assertIsNone(source_availability.classify({**row, **changed}))
                for kind in ['response', 'budget']:
                    changed = copy.deepcopy(row)
                    for attempt in changed['source_attempts']:
                        if attempt.get('failure') == 'TimeoutError': attempt['failure_kind'] = kind
                    self.assertIsNone(source_availability.classify(changed))

    def test_pa_actual_failed_transport_is_source_unavailable(self):
        cases = json.loads((FIXTURES / 'source-failures.json').read_bytes())
        row = next(c['rows'][0] for c in cases if c['state'] == 'PA')
        old = prior_function('deployment/source_availability.py', 'classify', vars(source_availability))
        self.assertIsNone(old(row))
        result = source_availability.apply(copy.deepcopy(row))
        self.assertEqual(result['status'], 'Site Not Reachable')
        self.assertEqual(result['source_availability']['signal'], 'PA_SOURCE_TRANSPORT_FAILED')
        for change in [dict(source_attempts=[]), dict(success=True), dict(state='NC'),
                       dict(confirmation_required=True), dict(status='Not Registered')]:
            self.assertIsNone(source_availability.classify({**row, **change}))
        # Incomplete parsing and the optional name budget are not transport errors.
        for kind in ['response', 'budget']:
            changed = copy.deepcopy(row)
            for attempt in changed['source_attempts']:
                if attempt.get('failure'):
                    attempt['failure_kind'] = kind
            self.assertIsNone(source_availability.classify(changed))
