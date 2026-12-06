"""Official Oklahoma charity search and archived-source host allowlist."""

from urllib.parse import urlsplit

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
