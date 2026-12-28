"""Guard the exact scope of the current Arkansas/Alabama correction against ACK."""
import ast, subprocess, unittest
from pathlib import Path


class CurrentRepairScope(unittest.TestCase):
    def test_only_documented_ar_al_master_functions_changed(self):
        before = ast.parse(subprocess.check_output(['git', 'show', '19a03bcdece1a0dde971faf0d2b910b444b1c728:registry_snapshot_server.py'], text=True, encoding='utf8'))
        after = ast.parse(Path('registry_snapshot_server.py').read_text(encoding='utf8'))
        allowed = {'ar_selected_truncated_candidates', 'search_ar_precise',
                   'abbreviated_ordered_name_review_candidate', 'final_four_search_candidate_scores',
                   'licensed_charity_identity', 'al_newer_abbreviated_registration',
                   'select_licensed_charity', 'final_four_browser_lookup'}
        for tree in [before, after]:
            tree.body = [node for node in tree.body if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.name not in allowed]
        self.assertEqual(ast.dump(before), ast.dump(after))

    def test_release_metadata_changes_only_the_label(self):
        before = subprocess.check_output(['git', 'show', '19a03bcdece1a0dde971faf0d2b910b444b1c728:deployment/lab_identity.py'], text=True, encoding='utf8')
        after = Path('deployment/lab_identity.py').read_text(encoding='utf8')
        self.assertEqual(after.replace("TRIAL_RELEASE_LABEL = '29.2ACL'", "TRIAL_RELEASE_LABEL = '29.2ACK'"), before)


if __name__ == '__main__':
    unittest.main()
