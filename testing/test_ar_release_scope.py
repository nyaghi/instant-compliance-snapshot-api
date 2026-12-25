"""Current authorized AR scope, against the deployed ABN runtime baseline."""
import ast,subprocess,hashlib,unittest
from pathlib import Path
class CurrentARScope(unittest.TestCase):
 def test_only_ar_master_and_history_functions_differ_from_abn(self):
  allowed={'registry_snapshot_server.py':{'ar_empty_stem_for_optional_word','resolve_identity_review','ar_rate_limit_page','ar_blocked_source_page','ar_wait_for_search_form','ar_result_rows','ar_candidate_identity','ar_complete_literal_result','ar_full_name_typo_reviewable','ar_returned_search_form','ar_empty_query_cover_for_form','search_ar_precise','search_ar_name_variants_once','search_ar_serialized'},'deployment/validated_search_history.py':{'ar_rows_start','ar_rows_original_complete','finish_ar'}}
  for path,names in allowed.items():
   with self.subTest(path=path):
    before=ast.parse(subprocess.check_output(['git','show','d3f9cac:'+path],text=True,encoding='utf8'));after=ast.parse(Path(path).read_text(encoding='utf8'))
    for tree in [before,after]:tree.body=[n for n in tree.body if not isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))or n.name not in names]
    self.assertEqual(hashlib.sha256(ast.dump(before).encode()).hexdigest(),hashlib.sha256(ast.dump(after).encode()).hexdigest())
 def test_signed_date_change_is_strictly_ar_only(self):
  before=ast.parse(subprocess.check_output(['git','show','30e224b:registry_snapshot_server.py'],text=True,encoding='utf8'));after=ast.parse(Path('registry_snapshot_server.py').read_text(encoding='utf8'))
  old=next(n for n in before.body if isinstance(n,ast.FunctionDef) and n.name=='resolve_identity_review');new=next(n for n in after.body if isinstance(n,ast.FunctionDef) and n.name=='resolve_identity_review');removed=[]
  for node in ast.walk(new):
   for field,children in ast.iter_fields(node):
    if not isinstance(children,list):continue
    for child in list(children):
     if isinstance(child,ast.If) and ast.unparse(child.test).startswith("base['state'] == 'AR' and isinstance(chosen.get('initial'), str)"):
      removed.append(child);children.remove(child)
  self.assertEqual(len(removed),1);self.assertEqual(ast.dump(old),ast.dump(new))
 def test_pa_recovery_logic_and_all_other_states_are_unchanged(self):
  before=subprocess.check_output(['git','show','d3f9cac:deployment/post-run-recovery.js'],text=True,encoding='utf8').replace('\r','');after=Path('deployment/post-run-recovery.js').read_text(encoding='utf8').replace("['AR','PA'].includes(row.state)","row.state === 'PA'")
  old="""((row.state === 'AR' && next.source_availability.kind === 'source_error' &&
                     ['AR_SOURCE_ACCESS_BLOCKED','AR_INITIAL_SOURCE_UNREACHABLE','AR_SOURCE_MAINTENANCE'].includes(next.source_availability.signal)) ||
                    (row.state === 'PA' && next.source_availability.kind === 'transport_error' &&
                     next.source_availability.signal === 'PA_SOURCE_TRANSPORT_FAILED'))"""
  new="""(next.source_availability.kind === 'transport_error' &&
                    next.source_availability.signal === 'PA_SOURCE_TRANSPORT_FAILED')"""
  self.assertIn(old,after);self.assertEqual(after.replace(old,new),before)
if __name__=='__main__':unittest.main()
