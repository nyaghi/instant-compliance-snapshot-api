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

    def test_only_the_timed_out_request_receives_the_recovery_allowance(self):
        progress = SearchProgress()
        waits = []
        def latency(term, url, timeout):
            waits.append((term, timeout))
            return 15000 if term == 'MARIST COLLEGE' else 0
        first,_ = self.search(progress, latency=latency)
        second,_ = self.search(progress, latency=latency)
        self.assertFalse(first.success)
        self.assertTrue(second.success)
        self.assertEqual([n for term,n in waits if term=='MARIST COLLEGE'], [12000,24000])
        self.assertTrue(all(n==12000 for term,n in waits if term!='MARIST COLLEGE'))
        self.assertIsNone(progress.timed_out_request)
