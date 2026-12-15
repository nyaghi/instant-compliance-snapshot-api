"""AL/NC/AR/MI gates; set each state's CC_*_ROSTER500 to the recorded roster.

The historical scope guards compare against earlier release allowlists. The
latest MI guard proves all other YM master functions and unrelated availability
logic remain identical. All functional cases from those modules still run.
"""
import unittest
from testing import test_al_pending_exemption,test_nc_core_word_queries,test_ar_complete_literal_coverage,test_mi_http_source_failure

SUPERSEDED={
 'test_only_approved_alabama_and_nc_functions_changed',
 'test_only_nc_planner_changed_since_alabama_release',
 'test_only_approved_ar_functions_changed_since_yk',
}

def load_tests(loader,tests,pattern):
    result=unittest.TestSuite()
    for module in [test_al_pending_exemption,test_nc_core_word_queries,test_ar_complete_literal_coverage,test_mi_http_source_failure]:
        for group in loader.loadTestsFromModule(module):
            for case in group:
                if case._testMethodName not in SUPERSEDED:result.addTest(case)
    return result

if __name__=='__main__':unittest.main(verbosity=2)
