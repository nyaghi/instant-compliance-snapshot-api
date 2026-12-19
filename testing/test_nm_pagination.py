"""Offline pagination replay; never performs a live registry search."""
import copy,json,os,re,unittest
from pathlib import Path
from unittest.mock import patch
import registry_snapshot_server as c

class Pagination(unittest.TestCase):
 def test_actual_nested_record_spans_are_not_page_numbers(self):
  from bs4 import BeautifulSoup
  soup=BeautifulSoup(Path('testing/fixtures/nm-pager-nested-records-20261219.html').read_text(encoding='utf-8'),'html.parser')
  grid=soup.select_one('#MainContent_GridView1')
  old=[s.get_text(strip=True) for s in grid.select('table span') if s.get_text(strip=True).isdigit()]
  self.assertEqual(old,['1','20005','21128'])
  links=[a for a in grid.select('a') if re.fullmatch(r"javascript:__doPostBack\('ctl00\$MainContent\$GridView1','Page\$\d+'\)",a.get('href',''))]
  selected=[s.get_text(strip=True) for a in links for s in a.find_parent('table').select('span') if s.get_text(strip=True).isdigit()]
  self.assertEqual(selected,['1'])

 def test_actual_grid_is_accepted_only_in_full(self):
  f=json.loads(Path('testing/fixtures/nm-paginated-grid-20261218.json').read_text(encoding='utf-8'))
  q=dict(state='NM',operation='search',ein='208084828',name=f['name'])
  rows=[dict(name=re.sub(r'\s*\(\d{2}-\d{7}\)$','',r['text']).strip(),ein=r['href'].split('FEIN=')[1].replace('-','')) for page in f['pages'] for r in page]
  good=dict(query=q,complete=True,rows=rows,total=1346)
  self.assertEqual(len(c.nm_browser_clean_evidence(good,q)['rows']),1346)
  for change in [dict(complete=False),dict(rows=rows[:1000]),dict(total=1347),dict(rows=rows[:-1]+[rows[0]]),dict(query=q|{'name':'changed'})]:
   with self.assertRaises(ValueError):c.nm_browser_clean_evidence(good|change,q)
  record=dict(state='NM',ein=q['ein'])
  compact=c.final_four_compact_search_evidence(record,c.nm_browser_clean_evidence(good,q))
  self.assertEqual(compact['rows'],[]);self.assertEqual(record['nm_search_audits'][0]['source_total'],1346)

 def test_500_distinct_master_positives_completed_negatives_and_adverse_controls(self):
  roster=json.loads(Path(os.environ['CC_INSTALLED_ROSTER500']).read_text(encoding='utf-8'))
  self.assertEqual(len({c.canonical_ein_digits(r['ein']) for r in roster}),500)
  for org in roster:
   ein=c.canonical_ein_digits(org['ein']);target=dict(name=org['name'],ein=ein)
   unrelated=[dict(name='Unrelated '+str(i),ein=str(900000000+i)) for i in range(1000) if str(900000000+i)!=ein]
   organization=c.checker.Organization(org['name'],org['ein'])
   for positive in [False,True]:
    def source(q):
     if q['operation']=='search':
      rows=unrelated+([target] if positive and q['name'] else [])
      return dict(query=q,complete=True,rows=rows,total=len(rows))
     return dict(query=q,complete=True,name=org['name'],ein=ein,history_rows=[['2025','Registration Submitted 20250000123456789','1/15/2026']],financial_periods=[dict(tax_year=2025,period_start='1/1/2025',period_end='12/31/2025')])
    with patch.object(c,'licensed_charity_names',return_value=([org['name']],[])):
     result=c.nm_browser_lookup(organization,source)
    self.assertTrue(result.success)
    self.assertEqual(result.status,'Current' if positive else 'Not Registered')
    if positive:self.assertEqual(c.canonical_ein_digits(result.matched_registry_identifier),ein)
   q=dict(state='NM',operation='search',ein=ein,name=org['name'])
   incomplete=dict(query=q,complete=False,rows=unrelated,total=1001)
   with self.assertRaises(ValueError):c.nm_browser_clean_evidence(incomplete,q)
   bad=dict(query=q,complete=True,rows=[target|{'ein':'000000000'}],total=1)
   with self.assertRaises(ValueError):c.nm_browser_clean_evidence(bad,q)

 def test_search_bound_does_not_expand_detail_evidence(self):
  q=dict(state='NM',operation='search',ein='123456789',name='Example')
  rows=[dict(name='Example '+str(i),ein=str(100000000+i)) for i in range(5001)]
  with self.assertRaises(ValueError):c.nm_browser_clean_evidence(dict(query=q,complete=True,rows=rows,total=len(rows)),q)

if __name__=='__main__':unittest.main()
