import unittest
from testing.nd_replay_helpers import run, cc, SearchProgress


class NorthDakotaRecovery(unittest.TestCase):
    org = cc.checker.Organization('MARIST UNIVERSITY','14-1442493')
    aliases = ['MARIST COLLEGE']

    def search(self, progress, **kwargs):
        return run(self.org,self.aliases,lambda name: {},progress,**kwargs)

    def test_resume_preserves_reviewed_alias_and_search_history(self):
        progress = SearchProgress()
        first, attempts = self.search(progress, failed='MARIST COLLEGE')
        self.assertFalse(first.success)
        self.assertEqual(attempts, ['MARIST UNIVERSITY','MARIST COLLEGE'])
        second, resumed = self.search(progress)
        self.assertEqual(resumed, ['MARIST COLLEGE','Marist'])
        self.assertTrue(second.success)
        self.assertEqual(second.queries_attempted, ['MARIST UNIVERSITY','MARIST COLLEGE','Marist'])
        self.assertEqual(set(progress.covered), {'The MARIST UNIVERSITY','MARIST UNIVERSITY Inc'})

    def test_partial_response_cannot_cover_any_name(self):
        for signal in ({'hasMore':True},{'error':'unavailable'},{'totalCount':1}):
            with self.subTest(signal=signal):
                progress=SearchProgress()
                result,_=self.search(progress,extra=signal)
                self.assertFalse(result.success)
                self.assertFalse(progress.finished)

    def test_reviewed_form_is_covered_only_by_exhaustive_broader_source(self):
        progress=SearchProgress()
        result,names=run(self.org,['The MARIST UNIVERSITY'],lambda name:{},progress)
        self.assertTrue(result.success)
        self.assertNotIn('The MARIST UNIVERSITY', names)
        self.assertEqual(progress.covered['The MARIST UNIVERSITY'],'MARIST UNIVERSITY')
        unrelated={'1':{'TITLE':['Unrelated entity'],'ID':1,'STATUS':'Active'}}
        positive, actual=run(self.org,['The MARIST UNIVERSITY'],lambda n:unrelated,SearchProgress())
        self.assertIn('The MARIST UNIVERSITY',actual)
        for alias in ('MARIST COLLEGE','MARIST UNIVERSITY FOUNDATION'):
            verified,names=run(self.org,[alias],lambda n:{},SearchProgress())
            self.assertIn(alias,names)

    def test_slow_responses_use_the_existing_attempt_deadline(self):
        progress = SearchProgress()
        waits = []
        def latency(term, url, timeout):
            waits.append(timeout)
            return 15500
        result,_ = self.search(progress, latency=latency)
        self.assertTrue(result.success)
        self.assertTrue(all(15500 < n <= 35000 for n in waits))
        self.assertFalse(progress.timed_out_request)

    def test_slow_healthy_session_retains_its_page_and_overall_deadline(self):
        from unittest.mock import patch
        clock = [100.0]
        def latency(term, url, timeout):
            clock[0] += min(14000,timeout)/1000
            return 14000
        progress = SearchProgress()
        with patch.object(cc.time, 'perf_counter', side_effect=lambda:clock[0]):
            result,terms = self.search(progress, latency=latency)
        self.assertTrue(result.success)
        self.assertEqual(terms,['MARIST UNIVERSITY','MARIST COLLEGE','Marist'])
        self.assertEqual(clock[0],142)
        self.assertEqual(progress.lookup_deadline,170)

    def test_outage_exhausts_the_two_attempts_without_making_a_negative(self):
        from unittest.mock import patch
        clock = [100.0]
        def latency(term, url, timeout):
            clock[0] += timeout/1000
            return 40000
        progress=SearchProgress()
        with patch.object(cc.time,'perf_counter',side_effect=lambda:clock[0]):
            for attempt in range(2):
                result,_=self.search(progress,latency=latency)
                self.assertFalse(result.success)
        self.assertEqual(clock[0],170)
        self.assertFalse(progress.finished)

    def test_expired_source_budget_remains_unreachable_in_aurora(self):
        from unittest.mock import patch
        from deployment.source_availability import apply
        progress=SearchProgress()
        progress.lookup_deadline=100
        with patch.object(cc.time, 'perf_counter', return_value=101):
            result,_=self.search(progress)
        data=dict(state='ND',success=result.success,status=result.status,
                  raw_status_text=result.raw_status_text,source_note=result.source_note,
                  reason_code=cc.reason_code_for_result(result,result.status))
        apply(data)
        self.assertEqual(data['status'],'Site Not Reachable')
        self.assertEqual(data['source_availability']['kind'],'deadline_exhausted')

    def test_casey_article_and_suffix_are_covered_only_by_a_proven_empty(self):
        progress=SearchProgress()
        progress.finished['Annie E Casey Foundation']=True
        self.assertTrue(progress.skip('THE ANNIE E CASEY FOUNDATION INC'))
        self.assertFalse(progress.skip('CASEY ANNIE E FOUNDATION INC'))
        self.assertFalse(progress.skip('ANNIE E CASEY FOUNDATION OF NEW YORK'))
        progress.finished['Annie E Casey Foundation']=False
        self.assertFalse(progress.skip('THE ANNIE E CASEY FOUNDATION INC'))
