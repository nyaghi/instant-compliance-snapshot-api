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

    def test_reviewed_name_is_searched_even_after_empty_contains(self):
        progress=SearchProgress()
        result,names=run(self.org,['The MARIST UNIVERSITY'],lambda name:{},progress)
        self.assertTrue(result.success)
        self.assertIn('The MARIST UNIVERSITY', names)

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
