"""Generate actual master failure payloads for the controlled retry integration."""
import json,socket,sys,time
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import registry_snapshot_server as m

cases=json.loads(Path(sys.argv[1]).read_bytes());assert len(cases)==500 and len({c['ein']for c in cases})==500
rows=[]
with patch.object(socket.socket,'connect',side_effect=AssertionError('No network in local replay')),\
     patch.object(m,'trial_identity',return_value={'origin':'local','permanent_staging':True}),\
     patch.object(m,'response_data_for_lookup',side_effect=lambda result,*args,**kwargs:dict(vars(result))):
 for org in cases:
  query={'state':'MS','operation':'search','name':org['name']}
  record={'state':'MS','organization_name':org['name'],'ein':org['ein'],'issued':time.time(),'completed':[],'pending':{'query_id':'controlled','query':query}}
  row=m.final_four_connector_failure(record,'NY_CONNECTOR_MS_SEARCH_DENIED')
  assert row['status']=='Site Not Reachable'and row['reason_code']=='MS_SEARCH_ACCESS_DENIED'
  assert row['source_availability']['signal']=='MS_SEARCH_ACCESS_DENIED'and row['source_availability']['terminal']is False
  rows.append({k:row[k]for k in['state','organization_name','ein','status','success','reason_code','status_reason','source_availability']})
  cooldown=m.final_four_connector_failure(record,'NY_CONNECTOR_MS_SEARCH_COOLDOWN');assert cooldown['reason_code']=='MS_SEARCH_COOLDOWN'
  partial=m.final_four_connector_failure({**record,'completed':[{'query':query}]},'NY_CONNECTOR_MS_SEARCH_DENIED')
  assert partial['status']=='Unable to Confirm'and partial['reason_code']=='MS_PARTIAL_SEARCH_DENIED'
Path(sys.argv[2]).write_text(json.dumps(rows,indent=2))
print('500 distinct organizations: actual master first-denial, source-cooldown and partial-coverage classifications passed; no network.')
