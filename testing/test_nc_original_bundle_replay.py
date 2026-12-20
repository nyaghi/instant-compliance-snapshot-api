"""Permanent original-source regression; one organization, never 500 cases."""
import contextlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deployment import nc_selected_history
from testing.replay_nc_source_bundle import run

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'testing/fixtures/nc-cure-sma-original-bundle-20261220'


class OriginalBundleReplay(unittest.TestCase):
    def test_original_pages_are_read_together_before_selecting_the_national_record(self):
        source=ROOT/'testing/fixtures/nc-rmhc-paginated-original-bundle-20261220'
        with tempfile.TemporaryDirectory()as folder,contextlib.redirect_stdout(io.StringIO()):
            case=Path(folder)/'case';shutil.copytree(source,case)
            self.assertTrue(run(case))
            result=json.loads((case/'LOCAL-REPLAY.json').read_text())
            self.assertEqual(result['original_pagination_replays'][0]['pages_visited'],[1,2])
            self.assertEqual(result['source_response_counts'][0]['returned_rows'],50)
            self.assertEqual(result['final_result']['matched_registry_identifier'],'EX000947')

    def test_numberless_source_control_prior_worker_rejects_candidate_retains_original(self):
        # Source rows/pixels are real. The EIN is explicitly a local dummy;
        # this exercises the path and counts zero toward the500-source gate.
        source=ROOT/'testing/fixtures/nc-numberless-original-control-20261220'
        with tempfile.TemporaryDirectory()as folder,contextlib.redirect_stdout(io.StringIO()):
            old=Path(folder)/'prior';candidate=Path(folder)/'candidate'
            shutil.copytree(source,old);shutil.copytree(source,candidate)
            with self.assertRaises(AssertionError):run(old,worker_revision='base')
            prior=json.loads((old/'LOCAL-REPLAY.json').read_text())
            self.assertEqual(prior['worker_replay']['steps'][-1]['error'],'NY_CONNECTOR_INVALID_SEQUENCE')
            self.assertTrue(run(candidate))
            current=json.loads((candidate/'LOCAL-REPLAY.json').read_text())
            self.assertTrue(current['native_match_control_exercised'])
            self.assertTrue(current['final_result']['evidence_url'].startswith('/state-snapshots/'))

    def test_real_protocol_exposes_prior_missing_renewal_and_candidate_preserves_it(self):
        prior=subprocess.check_output(['git','show',
            '65e415f40afb4eae18d9647dfea1d4fd4b38cdde:deployment/nc_selected_history.py'],
            cwd=ROOT,text=True,encoding='utf-8')
        scope={};exec(compile(prior,'prior-nc-selected-history','exec'),scope)
        with tempfile.TemporaryDirectory() as folder,contextlib.redirect_stdout(io.StringIO()):
            old=Path(folder)/'prior';candidate=Path(folder)/'candidate'
            shutil.copytree(SOURCE,old);shutil.copytree(SOURCE,candidate)
            with patch.object(nc_selected_history,'enrich',scope['enrich']):
                with self.assertRaisesRegex(AssertionError,'renewal_date'):
                    run(old)
            self.assertTrue(run(candidate))


if __name__=='__main__':unittest.main()
