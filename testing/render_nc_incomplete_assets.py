"""Render actual staging assets using deployed LF checkout bytes."""
import hashlib,json,os,sys
from pathlib import Path
from unittest.mock import patch
from deployment import performance_lab as p

out=Path(sys.argv[1]);origin='https://charityclarity-final-four-29-2.onrender.com';original=Path.read_bytes
def deployed(file):
    data=original(file)
    return data.replace(b'\r\n',b'\n')if file.suffix in {'.js','.html','.css'}else data
proof={}
with patch.dict(os.environ,{'CE_PERMANENT_STAGING':'1'}),\
     patch.object(p,'trial_identity',return_value={'origin':origin,'permanent_staging':True}),\
     patch.object(p,'LAB_ORIGIN',origin),patch.object(Path,'read_bytes',deployed):
    for route,name in [('/ny-connector.js','YP-served-ny-connector.js'),('/identity-review.js','YP-served-identity-review.js'),
      ('/?collector_layout=duo&aurora_connector_test=background','YP-served-index.html')]:
        data,mime=p.lab_asset(route);(out/name).write_bytes(data);proof[route]=hashlib.sha256(data).hexdigest()
        if name=='YP-served-ny-connector.js':
            assert data.count(b'nc_partial_candidates:completed.nc_partial_candidates')==1
            assert b'const API = "'+origin.encode()+b'"'in data
(out/'YP-EXPECTED-ASSETS.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
