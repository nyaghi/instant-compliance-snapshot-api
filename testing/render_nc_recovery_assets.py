"""Render the actual staging asset assembly using deployed LF checkout bytes."""
import hashlib,json,os,sys
from pathlib import Path
from unittest.mock import patch
from deployment import performance_lab as p

out=Path(sys.argv[1]);origin='https://charityclarity-final-four-29-2.onrender.com'
original=Path.read_bytes
def deployed_bytes(file):
    data=original(file)
    return data.replace(b'\r\n',b'\n') if file.suffix in {'.js','.html','.css'} else data
proof={}
with patch.dict(os.environ,{'CE_PERMANENT_STAGING':'1'}),\
     patch.object(p,'trial_identity',return_value={'origin':origin,'permanent_staging':True}),\
     patch.object(p,'LAB_ORIGIN',origin),patch.object(Path,'read_bytes',deployed_bytes):
    for route,name in [('/ny-connector.js','YO-served-ny-connector.js'),
                       ('/?collector_layout=duo&aurora_connector_test=background','YO-served-index.html')]:
        data,mime=p.lab_asset(route)
        assert origin.encode() in data
        (out/name).write_bytes(data);proof[route]=hashlib.sha256(data).hexdigest()
        if name.endswith('.js'):
            assert data.count(b'async function waitNcRateLimitRecovery')==1
            assert data.count(b'await waitNcRateLimitRecovery(state,registryState,signal,lookupDeadline,onProgress)')==1
            assert b'const API = "'+origin.encode()+b'"' in data
(out/'YO-EXPECTED-ASSETS.json').write_text(json.dumps(proof,indent=2))
print(json.dumps(proof))
