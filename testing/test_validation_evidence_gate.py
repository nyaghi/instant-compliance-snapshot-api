"""Accounting controls only. Generated fixtures here are not registry validation."""
import copy
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from testing.validation_evidence_gate import evaluate,REQUIRED_STAGES


class EvidenceAccounting(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.manifest={'evidence_roots':[str(self.root)],'affected_states':['NC'],
          'candidate_commit':'unit-test-only','official_domains':{'NC':['www.sosnc.gov']},
          'required_source_conditions':{'NC':['numberless']},'cases':[]}

    def case(self,key='000000001'):
        body=self.root/'source.html';body.write_text('<main>Unit-test source stand-in</main>')
        digest=hashlib.sha256(body.read_bytes()).hexdigest()
        receipt=self.root/'receipt.json';receipt.write_text(json.dumps({'state':'NC','organization_key':key,
          'source_sha256':digest,'capture_method':'browser_registry_read','synthetic':False}))
        return {'state':'NC','organization_key':key,'organization_name':'Unit-test case',
          'source_conditions':['numberless'],'source':{'kind':'original_capture','input_mutations':[],
           'url':'https://www.sosnc.gov/public-source','observed_at':'unit-test-only','path':str(body),'sha256':digest,
           'receipt_path':str(receipt),'receipt_sha256':hashlib.sha256(receipt.read_bytes()).hexdigest()},
          'test':{'candidate_commit':'unit-test-only','original_source_reviewed':True,
                  'stages':{x:{'outcome':'passed'}for x in REQUIRED_STAGES}}}

    def test_five_hundred_renamed_model_inputs_do_not_satisfy_the_gate(self):
        case=self.case();case['source']['kind']='controlled_model'
        for n in range(500):self.manifest['cases'].append(case|{'organization_key':str(n)})
        result=evaluate(self.manifest)
        self.assertFalse(result['passed']);self.assertEqual(result['states']['NC']['shortfall'],100)

    def test_copied_capture_cannot_count_under_other_organization_names_or_multiple_times(self):
        case=self.case();self.manifest['cases']=[case,copy.deepcopy(case),case|{'organization_key':'000000002'}]
        result=evaluate(self.manifest)['states']['NC']
        self.assertEqual(result['qualified_organizations'],1);self.assertEqual(result['shortfall'],99)
        self.assertEqual(len(result['excluded']),2)

    def test_missing_stage_tampered_source_or_wrong_candidate_cannot_pass(self):
        case=self.case();case['test']['stages']['identity']={'outcome':'pending'}
        self.manifest['cases']=[case];self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],0)
        case['test']['stages']['identity']={'outcome':'passed'};case['test']['candidate_commit']='other'
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],0)
        case['test']['candidate_commit']='unit-test-only';Path(case['source']['path']).write_text('changed')
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],0)

    def test_dataset_rows_must_match_original_values_and_organization(self):
        file=self.root/'data.csv';file.write_text('id,ein,name\n1,000000001,First\n2,000000002,Second\n')
        case=self.case();case['source']={'kind':'official_dataset_row','input_mutations':[],
          'url':'https://www.sosnc.gov/master.csv','observed_at':'unit-test-only','path':str(file),
          'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'row_id_field':'id','row_id':'1',
          'organization_id_field':'ein','organization_id_value':'000000001',
          'row_sha256':hashlib.sha256(json.dumps({'id':'1','ein':'000000001','name':'First'},sort_keys=True,separators=(',',':')).encode()).hexdigest()}
        self.manifest['cases']=[case]
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],1)
        case['source']['row_sha256']='changed'
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],0)

    def test_empty_state_or_coverage_definitions_cannot_create_a_pass(self):
        for change in [{'affected_states':[]}, {'required_source_conditions':{}}, {'candidate_commit':''}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                evaluate(self.manifest|change)

    def test_coverage_counts_distinct_organizations_once_and_requires_three_examples(self):
        case=self.case();self.manifest['cases']=[case,copy.deepcopy(case)]
        self.manifest['minimum_condition_examples']=3
        result=evaluate(self.manifest)['states']['NC']
        self.assertEqual(result['condition_counts']['numberless'],1)
        self.assertEqual(result['condition_shortfalls'],{'numberless':2})
        self.assertFalse(result['passed'])

    def test_core_path_stages_cannot_be_waived_and_confirmation_must_be_accounted_for(self):
        case=self.case();self.manifest['cases']=[case]
        case['test']['stages']['acquisition']={'outcome':'not_applicable','reason':'only a status was returned'}
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],0)
        case['test']['stages']['acquisition']={'outcome':'passed'}
        del case['test']['stages']['signed_confirmation']
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],0)
        case['test']['stages']['signed_confirmation']={'outcome':'not_applicable','reason':'no ambiguous identity in this case'}
        self.assertEqual(evaluate(self.manifest)['states']['NC']['qualified_organizations'],1)


if __name__=='__main__':unittest.main()
