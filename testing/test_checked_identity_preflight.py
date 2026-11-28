"""Run the served staging preflight guard for both entered and EIN-derived names."""
import json
import os
from pathlib import Path
import re
import subprocess
from unittest import TestCase
from unittest.mock import patch

from deployment import performance_lab


class CheckedIdentityPreflight(TestCase):
    def test_rendered_guard_accepts_stable_affiliates_but_rejects_edits(self):
        root = Path(__file__).resolve().parents[1]
        with patch.object(performance_lab, "trial_identity", return_value={"permanent_staging":True}):
            page = performance_lab.final_four_asset("index.html", (root / "web-staging/index.html").read_text("utf8"))
        form = page[page.index('form.addEventListener("submit", async (event)'):]
        setup = re.search(r"const organizationNameValue = [^\n]+\n\s*const registryMatchingName = [^\n]+", form)[0]
        guard = re.search(r"if \((organizationNameValue !== organizationName.value.trim\(\).*?)\) \{\s*await window.CCNYConnector\?\.release", form, re.S)[1]
        self.assertIn("runStateChecks(states, einValue, emailValue, registryMatchingName", form)
        roster_path = os.environ.get("CC_TN_ROSTER")
        names = [r["name"] for r in json.loads(Path(roster_path).read_bytes())[:100]] if roster_path else ["Example Organization"]
        program = """
        const assert=require('node:assert/strict');
        const input=JSON.parse(require('fs').readFileSync(0,'utf8'));
        const run=new Function('initial','after','edit','afterEin',`
          let scope=initial;
          const window={CCIdentity:{matchingName:()=>scope,ready:()=>true}};
          const organizationName={value:'Family name'},ein={value:'123456789'},email={value:'qa@example.org'};
          const einValue=ein.value,emailValue=email.value,states=['TN','AR'];
          const selectedStates=()=>states,namesRequired=()=>true;
          ${input.setup}
          scope=after;
          if(edit)organizationName.value='Edited';
          ein.value=afterEin;
          return {rejected:(${input.guard}),target:registryMatchingName};
        `);
        for(const name of input.names){
          const target=name+' - Denver Chapter';
          assert.deepEqual(run(target,target,false,'123456789'),{rejected:false,target});
          assert.equal(run(target,target,true,'123456789').rejected,true);
          assert.equal(run(target,name,false,'123456789').rejected,true);
          assert.equal(run(target,target,false,'000000000').rejected,true);
          assert.equal(run('','',false,'123456789').rejected,false);
        }
        """
        result=subprocess.run(["node","-e",program],input=json.dumps(dict(setup=setup,guard=guard,names=names)),
                              text=True,capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr)
