"""Offline California evidence and Florida deadline replays against archived organizations."""
import json
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import registry_snapshot_server as server
from deployment.source_visual_adapters import ca_registration_without_expiration
from deployment.source_availability import apply

def replay_case(org, panel):
    ca = org["states"]["CA"]
    name = ca["name"] or org["name"]
    number = ca["identifier"] or org["ein"].replace("-", "")
    shown = panel.replace('LIBERTY COUNSEL ACTION', name).replace('086938',number)
    assert ca_registration_without_expiration(shown, name, number, revoked=True)
    assert not ca_registration_without_expiration(shown, name, number)
    for changed in (shown.replace('Registration Number','Missing'), shown.replace('Revoked','Pending'),
                    shown.replace('Initial Registration Date','Unavailable'),shown.replace('Compliance Status','Current Expiration Date'),
                    shown.replace('5302069','')):
        assert not ca_registration_without_expiration(changed,name,number,revoked=True)
    assert not ca_registration_without_expiration(shown,name+' Foundation',number,revoked=True)
    assert ca_registration_without_expiration(shown.replace('Revoked','Registered'),name,number)

    compact = shown.replace('Revoked', 'Registered').replace('Reporting Status', '')
    import re
    from datetime import datetime
    initial = re.search(r'Initial Registration Date\s+(\d{2}/\d{2}/\d{4})', compact)[1]
    identity = ('5302069', 'Registered', datetime.strptime(initial, '%m/%d/%Y').date().isoformat())
    assert ca_registration_without_expiration(compact, name, number, identity=identity)
    revoked_compact = compact.replace('Registered','Revoked')
    revoked_identity = (identity[0], 'Revoked', identity[2])
    assert ca_registration_without_expiration(revoked_compact, name, number, revoked=True, identity=revoked_identity)
    for different in (None, identity, (identity[0], 'Revoked', '1900-01-01'), ('5302068', *revoked_identity[1:])):
        assert not ca_registration_without_expiration(revoked_compact, name, number, revoked=True, identity=different)
    for different in (None, ('5302068', *identity[1:]), (identity[0], 'Pending', identity[2]),
                      (*identity[:2], None), (*identity[:2], '1900-01-01')):
        assert not ca_registration_without_expiration(compact, name, number, identity=different)
    assert not ca_registration_without_expiration(compact, name, number+'0', identity=identity)

    state=org["states"]["FL"]
    incomplete=dict(state='FL',status='Site Not Reachable',reason_code='FL_INCOMPLETE_SEARCH',success=False,
        source_note='The new Florida portal was checked. The legacy search still needs a usable response.',
        error='FL lookup exceeded its bounded search window',matched_registry_identifier='')
    # A real positive arriving on the bounded second request must still win.
    good=dict(state='FL',success=True,status=state["status"] if state["status"] in {"Current","Exempt","Delinquent","Upcoming Filing"} else "Current",matched_registry_identifier=state["identifier"],
              reason_code='MATCH_NAME_EXACT',matched_registry_name=state["name"])
    for remaining,expected in ((2,1),(12,2)):
        with patch.object(server,'run_state_lookup',side_effect=[incomplete.copy(),good.copy()]) as lookup, \
             patch.object(server,'fl_shared_lookup_deadline',return_value=server.time.monotonic()+remaining), \
             patch.object(server,'SINGLE_STATE_SEMANTIC_RETRY_DELAY_SECONDS',0):
            out=server._run_single_state_lookup_reliably_core(org['name'],org['ein'],'FL')
            assert lookup.call_count==expected
            assert out['status']==(incomplete if expected==1 else good)['status']
    result=server.checker.StateResult(org['name'],org['ein'],'FL','Site Not Reachable','')
    result.reason_code=incomplete['reason_code']; result.source_note=incomplete['source_note']
    assert 'legacy registry' in server.comments_for_result_base(result,'','Site Not Reachable')
    blocked=dict(incomplete,reason_code='FL_SOURCE_NOT_RESPONDING',fl_modern_empty_legacy_error=True)
    assert 'application error' in apply(blocked)['comments']
    assert blocked['status']=='Site Not Reachable'

if __name__=='__main__':
    cases=json.loads(Path(sys.argv[1]).read_bytes())
    panel=Path(sys.argv[2]).read_text(encoding='utf8')
    assert len({c["ein"] for c in cases})==150
    for org in cases:replay_case(org,panel)
    print('150 distinct CA and FL organization cases passed.')
