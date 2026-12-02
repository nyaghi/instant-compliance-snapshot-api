"""Progress for one North Dakota lookup, including its automatic recovery."""
import re


def key(value):
    return ' '.join(re.findall(r'[a-z0-9]+', str(value).lower()))


class SearchProgress:
    def __init__(self):
        self.finished = {}
        self.submitted = []
        self.covered = {}
        self.pending = None
        self.timed_out_request = None
        self.response_timing = []
        self.lookup_deadline = None
        self.verification_required = False

    def skip(self, query):
        if query in self.finished:
            return True
        # The actual unfiltered Contains response must prove zero rows. Adding
        # only an article or legal suffix cannot produce a row that it omitted.
        narrow = key(query)
        for prior, empty_contains in self.finished.items():
            if not empty_contains:
                continue
            base = key(prior)
            wrappers = {base, 'the ' + base, base + ' inc', base + ' the',
                        'the ' + base + ' inc'}
            if base and narrow in wrappers:
                self.covered[query] = prior
                return True
        return False

    def summary(self, success=False):
        return dict(submitted=self.submitted, completed=list(self.finished),
                    covered=dict(self.covered), pending=None if success else self.pending,
                    response_timing=list(self.response_timing))


def verification_page(response, url):
    # FirstStop's document response explicitly identifies a challenge. A plain
    # 403, a slow form, and an unrelated redirect are separate conditions.
    return (response is not None and response.url == url
            and response.headers.get('cf-mitigated') == 'challenge')


def verification_message(progress):
    if progress.submitted:
        return "North Dakota requires browser verification. Aurora could not finish the search."
    return "North Dakota requires browser verification. Aurora could not submit a search."


def bound_search(response, url, payload):
    if response.url != url or response.request.method != 'POST':
        return False
    actual = response.request.post_data_json
    return (isinstance(actual, dict) and actual == payload
            and actual.get('STARTS_WITH_YN') is False and actual.get('ACTIVE_ONLY_YN') is False)


def exhaustive_empty(data):
    # FirstStop's full empty response has just the displayed column definitions
    # and an empty row map. An unfamiliar shape cannot cover a different term.
    return (set(data) == {'template', 'rows'} and isinstance(data['template'], list)
            and bool(data['template']) and data['rows'] == {})


def incomplete_page(data):
    if any(data.get(k) for k in ('error', 'errors', 'truncated', 'hasMore', 'nextPage', 'errorMessage')):
        return True
    return any(isinstance(data.get(k), int) and data[k] > len(data['rows'])
               for k in ('total', 'totalCount', 'rowCount'))
