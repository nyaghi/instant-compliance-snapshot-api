"""Only the exact bundled staging release extends the mature wire contract."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

from deployment.connector_release import bundled_trial_connector_versions
import registry_snapshot_server as server


class BundledRelease(unittest.TestCase):
    def manifest(self, version, schema=3):
        return patch.object(Path, 'read_text', return_value=json.dumps({
            'manifest_version': schema, 'version': version}))

    def test_exact_trusted_build_only(self):
        for version in ('0.6.154', '0.6.155', '0.6.156'):
            with self.subTest(version=version), self.manifest(version):
                expected = {version} | ({'0.6.154'} if version == '0.6.155' else set())
                self.assertEqual(bundled_trial_connector_versions(), expected)

    def test_bad_manifest_and_new_protocol_do_not_extend_policy(self):
        for version in ('0.6.153', '0.7.1', '0.6.0154', '0.6.154 ', None, 154):
            with self.subTest(version=version), self.manifest(version):
                self.assertEqual(bundled_trial_connector_versions(), set())
        with self.manifest('0.6.154', 2):
            self.assertEqual(bundled_trial_connector_versions(), set())
        for failure in (OSError('unavailable'), ValueError('invalid JSON')):
            with patch.object(Path, 'read_text', side_effect=failure):
                self.assertEqual(bundled_trial_connector_versions(), set())

    def test_shipped_build_has_consistent_admission_detail_and_recovery(self):
        version = json.loads(Path('deployment/staging_connector/manifest.json').read_text())['version']
        self.assertIn(version, server.NY_TRIAL_CONNECTOR_VERSIONS)
        self.assertIn(version, server.NY_TRIAL_BROWSER_DETAIL_VERSIONS)
        self.assertIn(version, server.NY_TRIAL_IMAGE_RECOVERY_VERSIONS)
        self.assertNotIn('0.6.999', server.NY_TRIAL_CONNECTOR_VERSIONS)


if __name__ == '__main__':
    unittest.main()
