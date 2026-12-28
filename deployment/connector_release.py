"""The trusted bundled staging build shares the mature 0.6 wire contract."""
import json
import re
from pathlib import Path


def bundled_trial_connector_versions():
    try:
        manifest = json.loads((Path(__file__).with_name('staging_connector') / 'manifest.json').read_text(encoding='utf-8'))
        version = manifest.get('version')
        # Older exclusions stay explicit in the master policy. A new protocol
        # family requires a separate compatibility review; unknown client
        # releases are never accepted merely for being newer.
        if (manifest.get('manifest_version') == 3 and isinstance(version, str)
                and re.fullmatch(r'0\.6\.[1-9]\d*', version)
                and int(version.rsplit('.', 1)[1]) >= 154):
            # 155 changes only Oklahoma source-name binding. Keep the exact
            # previously validated 154 wire contract admitted during reload,
            # including NY/IL/GA detail and automatic-recovery capabilities.
            # 156 requires the DC short-alias narrowing reader; earlier readers
            # cannot claim that capability during fresh validation.
            previous = {"0.6.155": frozenset({"0.6.154"})}.get(version, frozenset())
            return frozenset({version}) | previous
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return frozenset()
