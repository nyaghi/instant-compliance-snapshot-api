"""Original Michigan query echoes; synthetic mutations do not add organizations."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
import registry_snapshot_server as m

ROOT = Path(__file__).parent/'fixtures/mi-quoted-20261224'
URL = 'https://www.ag.state.mi.us/CharitableTrust/frmDefault.aspx'
RESULT = 'https://www.ag.state.mi.us/CharitableTrust/frmSearchResults.aspx'


def original(name):
    raw = (ROOT/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == json.loads((ROOT/'PROVENANCE.json').read_bytes())['files'][name]
    return raw.decode('utf8')


def prior():
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_CONFIG_')}
    raw = subprocess.check_output(['git','show','7ab3d2b:registry_snapshot_server.py'],env=env).decode()
    node = next(n for n in ast.parse(raw).body if isinstance(n,ast.FunctionDef) and n.name=='mi_name_http_empty_queries')
    space = dict(vars(m))
    exec(compile(ast.Module(body=[node],type_ignores=[]),'prior-ABK','exec'),space)
    return space[node.name]


class OriginalQuotedResponses(unittest.TestCase):
    def read(self, function, source, query):
        def response(raw,url):
            r=MagicMock();r.status_code=200;r.url=url;r.history=[];r.iter_content.return_value=[raw.encode()]
            return r
        session=MagicMock()
        session.request.side_effect=[response(original('actual-name-form.html'),URL),response(source,RESULT)]
        org=SimpleNamespace(organization_name=query,ein='')
        with patch.object(m,'mi_name_fallback_queries',return_value=[query]):
            return function(session,org,{},time.perf_counter()+20)

    def test_three_original_query_echoes_fail_prior_and_complete_candidate(self):
        old=prior()
        for filename,query in [('cancer-name.html',"AMERICAN CHILDREN'S CANCER FOUNDATION, INC."),
                               ('believe-name.html',"BELIEVE IN TOMORROW NATIONAL CHILDREN'S FOUNDATION, INC."),
                               ('jude-name.html',"St. Jude Children's Research Hospital Inc.")]:
            with self.subTest(source=filename):
                source=original(filename)
                self.assertEqual(self.read(old,source,query),[])
                self.assertEqual(self.read(m.mi_name_http_empty_queries,source,query),[query])

    def test_wrong_query_partial_duplicate_echo_and_uncompleted_grid_still_reject(self):
        source=original('cancer-name.html');query="AMERICAN CHILDREN'S CANCER FOUNDATION, INC."
        for text in [source.replace('AMERICAN CHILDREN','OTHER CHILDREN'),source[:-7],
                     source.replace("CHILDREN''S","CHILDREN''''S"),
                     source.replace('No records found for your search criteria','Loading'),
                     source.replace('0 record(s) found','1 record(s) found')]:
            with self.subTest(mutation=text[:20]):
                self.assertEqual(self.read(m.mi_name_http_empty_queries,text,query),[])

    def test_documented_prefix_coverage_is_directional_and_keeps_every_word(self):
        with patch.object(m,'lab_mi_query_dominance_enabled',return_value=True):
            self.assertTrue(m.mi_completed_query_covers('Animal Rescue','Animals Rescue Inc.'))
            self.assertTrue(m.mi_completed_query_covers('Children Cancer Foundation',"Children's Cancer Foundation, Inc."))
            self.assertFalse(m.mi_completed_query_covers("Children's Cancer Foundation",'Children Cancer Foundation'))
            self.assertFalse(m.mi_completed_query_covers('Children Cancer Foundation','Children Cancer'))
            self.assertFalse(m.mi_completed_query_covers('Animal Shelter','Animals Rescue'))

    def test_standard_order_preserves_existing_bounded_query_set(self):
        org=m.checker.Organization("AMERICAN CHILDREN'S CANCER FOUNDATION, INC.",'272258044')
        with patch.object(m,'lab_mi_query_dominance_enabled',return_value=False):
            old=m.mi_name_fallback_queries(org)
        with patch.object(m,'lab_mi_query_dominance_enabled',return_value=True):
            new=m.mi_name_fallback_queries(org)
        self.assertEqual(set(new),set(old));self.assertLessEqual(len(new),4)
        self.assertEqual(new[0],"AMERICAN CHILDREN'S CANCER")
        self.assertEqual(new[1],'AMERICAN CHILDREN CANCER FOUNDATION')


if __name__=='__main__':unittest.main()
