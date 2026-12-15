"""AL/NC/AR repair gates; set each state's CC_*_ROSTER500 to the recorded roster.

The two historical AL/NC AST guards compare against their earlier release
scope. The new AR guard instead proves every other YK master function remains
identical, preserving the already validated AL/NC changes without widening
their old allowlists. All functional cases from those modules still run.
"""
import unittest
from testing import test_al_pending_exemption,test_nc_core_word_queries,test_ar_complete_literal_coverage

SUPERSEDED={
 'test_only_approved_alabama_and_nc_functions_changed',
 'test_only_nc_planner_changed_since_alabama_release',
}

def load_tests(loader,tests,pattern):
    result=unittest.TestSuite()
    for module in [test_al_pending_exemption,test_nc_core_word_queries,test_ar_complete_literal_coverage]:
        for group in loader.loadTestsFromModule(module):
            for case in group:
                if case._testMethodName not in SUPERSEDED:result.addTest(case)
    return result

if __name__=='__main__':unittest.main(verbosity=2)
