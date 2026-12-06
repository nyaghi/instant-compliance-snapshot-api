"""Official Oklahoma charity search and archived-source host allowlist."""

import re
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as BrowserTimeout

HOST = "business.sos.ok.gov"
ARCHIVED_HOSTS = frozenset({HOST, "www.sos.ok.gov"})
SEARCH_URL = f"https://{HOST}/corp/charityInquiryFind.aspx"
DETAIL_URL = f"https://{HOST}/corp/charityDetail.aspx?id="


class SearchSubmission:
    """Observe this form click without inspecting verification content or credentials."""

    def __init__(self, page):
        self.page = page
        self.verifying = False
        self.posted = False

    def observe(self, request):
        url = urlsplit(request.url)
        if url.scheme != "https":
            return
        if url.hostname == "challenges.cloudflare.com" and request.resource_type in {"xhr", "fetch"}:
            self.verifying = True
        elif (url.hostname == HOST and request.method == "POST"
              and url.path.casefold() == "/corp/charityinquiryfind.aspx"
              and request.frame == self.page.main_frame):
            self.posted = True

    @property
    def verification_without_search(self):
        return self.verifying and not self.posted


class DetailVerificationPending(Exception):
    """The official record URL was reached but the state withheld its fields."""

    def __init__(self, identifier):
        super().__init__(f"Oklahoma requires verification to display filing {identifier}")
        self.identifier = identifier


def read_detail(page, identifier, text, read_again, remaining_ms):
    """Only wait when the state actually displays its detail verification page."""
    lines = {line.strip().casefold() for line in text.splitlines()}
    if not {"security verification", "please complete the verification below to view entity detail."} <= lines:
        return text

    if not re.fullmatch(r"[0-9]+", identifier) or page.url != DETAIL_URL + identifier:
        raise ValueError("Oklahoma detail URL differs from the selected filing")
    try:
        page.locator("#charityDetailCard").wait_for(state="visible", timeout=remaining_ms())
    except (BrowserTimeout, TimeoutError) as exc:
        raise DetailVerificationPending(identifier) from exc
    fresh = read_again()
    if page.url != DETAIL_URL + identifier:
        raise ValueError("Oklahoma changed record during verification")
    if not re.search(r"(?im)^\s*Filing Number:\s*" + identifier + r"\s*$", fresh):
        raise ValueError("Oklahoma verified detail does not show the selected filing number")
    return fresh
