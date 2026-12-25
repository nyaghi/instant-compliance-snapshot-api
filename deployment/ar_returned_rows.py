"""Read the original AR response already received by this submitted search.

The public widget displays 50 records per page. A complete original response
below the existing 100-row allowance can prove its complete returned set;
the current DOM, query, columns, visible records and total must all agree.
No additional request, search variant, timeout or identity rule lives here.
"""
import hashlib
import json
import re
import time
from collections import Counter

from bs4 import BeautifulSoup
from deployment.validated_search_history import ar_results_bound

LIMIT = 100  # Preserve the existing exclusive completion limit.
FIELDS = ('name', 'type', 'status', 'registration_date')
HEADINGS = ['name', 'type', 'status', 'registration date']


def clean(value):
    return re.sub(r'\s+', ' ', str(value or '')).strip()


def signature(rows):
    return hashlib.sha256(json.dumps([[r.get(k, '') for k in FIELDS] for r in rows],
                                    separators=(',', ':')).encode()).hexdigest()


class CompleteRows(list):
    def __init__(self, rows, raw_rows, url, query, source_sha256):
        super().__init__(rows)
        self.raw_rows = raw_rows
        self.url, self.query = url, query
        self.source_sha256 = source_sha256
        self.signature = signature(self)


def complete(rows, url=None, query=None):
    return (isinstance(rows, CompleteRows) and 0 < len(rows) < LIMIT
            and ar_results_bound(rows.url, rows.query)
            and (url is None or url == rows.url)
            and (query is None or query == rows.query)
            and re.fullmatch(r'[a-f0-9]{64}', rows.source_sha256) is not None
            and signature(rows) == rows.signature)


class Probe:
    def __init__(self, page, query):
        self.page, self.query = page, query
        self.response = None
        self.listener = lambda request: self.capture(request)
        self.listening = False
        try:
            page.on('requestfinished', self.listener)
            self.listening = True
        except Exception:
            pass  # The original single-page reader remains usable without a hook.

    def capture(self, request):
        try:
            if request.resource_type != 'document' or not ar_results_bound(request.url, self.query):
                return
            response = request.response()
            if response is not None and response.status == 200:
                self.accept(response.url, response.status, response.body())
        except Exception:
            pass  # Missing proof retains the strict visible-grid path.

    def accept(self, url, status, raw):
        if status == 200 and ar_results_bound(url, self.query) and isinstance(raw, bytes) and len(raw) <= 2_000_000:
            self.response = (url, raw)

    def close(self):
        if self.listening:
            try:
                self.page.remove_listener('requestfinished', self.listener)
            except Exception:
                pass

    def read(self, org, master):
        if self.response is None or self.page.url != self.response[0]:
            return None
        url, raw = self.response
        soup = BeautifulSoup(raw, 'html.parser')
        tables = [t for t in soup.find_all('table')
                  if [clean(h.get_text()).casefold() for h in t.select('thead th')] == HEADINGS]
        if len(tables) != 1:
            return None
        values = [[clean(td.get_text()) for td in tr.find_all('td', recursive=False)]
                  for tr in tables[0].select('tbody tr')]
        if not values or len(values) >= LIMIT or any(len(v) != 4 or not all(v[:3]) for v in values):
            return None
        view = self.page.evaluate("""() => ({url:location.href, text:document.body.innerText,
          rows:Array.from(document.querySelectorAll('table tbody tr')).map(r =>
            Array.from(r.querySelectorAll('td')).map(c => c.innerText))})""")
        visible = [[clean(c) for c in row] for row in view['rows']]
        if view['url'] != url or not visible or any(len(row) != 4 for row in visible):
            return None
        if Counter(map(tuple, visible)) - Counter(map(tuple, values)):
            return None
        counts = re.findall(r'Showing\s+(\d+)\s+to\s+(\d+)\s+of\s+(\d+)\s+entries', view['text'], re.I)
        if counts:
            if any(int(start) != 1 or int(end) != len(visible) or int(total) != len(values)
                   for start, end, total in counts):
                return None
        elif Counter(map(tuple, visible)) != Counter(map(tuple, values)):
            return None
        rows = [dict(zip(FIELDS, v)) for v in values]
        for row in rows:
            row['name'] = master.structured_registry_name(row['name'], org.organization_name, org.ein)
        return CompleteRows(rows, values, url, self.query, hashlib.sha256(raw).hexdigest())


def reveal(page, row, org, master, deadline):
    """Show an already returned selected row before taking its native original."""
    url = page.url
    for _ in range(2):  # At most two public pages below the unchanged row limit.
        view = page.evaluate("""() => ({text:document.body.innerText,
          rows:Array.from(document.querySelectorAll('table tbody tr')).map(r =>
            Array.from(r.querySelectorAll('td')).map(c => c.innerText))})""")
        for values in view['rows']:
            values = list(map(clean, values))
            if (len(values) == 4 and master.structured_registry_name(values[0], org.organization_name, org.ein) == row['name']
                    and values[1:] == [row[k] for k in FIELDS[1:]]):
                return page.url == url
        counts = re.search(r'Showing\s+(\d+)\s+to\s+(\d+)\s+of\s+(\d+)\s+entries', view['text'], re.I)
        if not counts or time.perf_counter() + .5 >= deadline:
            return False
        if int(counts[1]) > 1:
            number = 1
        elif int(counts[2]) < int(counts[3]):
            number = 2
        else:
            return False
        link = page.locator(f'.dataTable-pagination a[data-page="{number}"]').first
        if not link.count():
            return False
        link.click(timeout=max(1, min(1000, int((deadline-time.perf_counter())*1000))))
        page.wait_for_function("start => {const m=document.body.innerText.match(/Showing\\s+(\\d+)\\s+to/);return m&&Number(m[1])===start}",
                               arg=(number-1)*50+1, timeout=max(1, min(1000, int((deadline-time.perf_counter())*1000))))
        if page.url != url:
            return False
    return False
