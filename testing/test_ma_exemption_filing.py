import unittest
from types import SimpleNamespace

from deployment import ma_exemption_filing as filing
import registry_snapshot_server as server


class MassachusettsExemption(unittest.TestCase):
    def test_competing_parent_accounts_require_review(self):
        org = SimpleNamespace(organization_name='Example Charity', ein='22-2222222')
        label = {'label': 'Example Charity (STATUTORILY EXEMPT)', 'value': '1'}
        chapter = {'label': 'Example Charity Chapter 9', 'value': '2'}
        self.assertEqual(server.ma_selection_candidate(org, [label, chapter]), label)
        competing = {'label': 'Example Charity', 'value': '3'}
        self.assertIsNone(server.ma_selection_candidate(org, [label, chapter, competing]))
        self.assertIsNone(server.ma_selection_candidate(org, [label, dict(label, value='4')]))

    def test_evidence_must_come_from_selected_account(self):
        label = 'Example Charity (STATUTORILY EXEMPT)'
        selected = label + '\nAG Account Number\n000012\nTax ID\nType'
        self.assertTrue(filing.selected_heading(selected, label, '000012'))
        self.assertFalse(filing.selected_heading(selected, label, '000013'))
        self.assertFalse(filing.selected_heading(selected.replace('Tax ID', 'Tax ID 99-2222222'), label, '000012'))
        self.assertFalse(filing.selected_heading(label + '\nExample Chapter\nAG Account Number\n000012\nTax ID\nType', label, '000012'))
