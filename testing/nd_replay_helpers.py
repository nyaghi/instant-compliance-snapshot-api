"""ND captured-name and automatic recovery contracts, using the production parser."""
import json
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
from deployment.nd_search_progress import SearchProgress, bound_search
from deployment.state_snapshots import CURRENT
import registry_snapshot_server as cc

def run(org, aliases, rows_for, progress, failed=None, detail=None, extra=None, latency=None, navigation=None):
    page = MagicMock()
    if navigation is not None:
        page.goto.return_value = navigation
        page.url = navigation.url
    field = page.locator.return_value.first
    filled = []
    field.fill.side_effect = filled.append
    def respond(predicate, timeout):
        name = filled[-1]
        payload = dict(SEARCH_VALUE=name, STARTS_WITH_YN=False, ACTIVE_ONLY_YN=False)
        url = 'https://firststop.sos.nd.gov/api/Records/charitablesearch'
        response = MagicMock(status=200, url=url, request=NS(method='POST',post_data_json=payload))
        if not predicate(response):
            response.url='https://firststop.sos.nd.gov/api/FilingDetail/charitable/1/false'
            assert predicate(response)
            data=detail or {'DRAWER_DETAIL_LIST':[{'LABEL':'Status','VALUE':'Active'}]}
        else:
            if failed==name:raise TimeoutError('waiting for state response')
            data={'template':['Name','Status'],'rows':rows_for(name),**(extra or {})}
        if latency and latency(name, response.url, timeout) > timeout:
            raise TimeoutError("simulated slow state response")
        response.json.return_value=data
        ctx=MagicMock();ctx.__enter__.return_value.value=response
        return ctx
    page.expect_response.side_effect=respond
    token=CURRENT.set(NS(nd_progress=progress) if progress else None)
    names=cc.REVIEWED_NAME_CONTEXT.set({cc.canonical_ein_digits(org.ein):aliases})
    try: result=cc.search_nd_completed(page,org)
    finally: cc.REVIEWED_NAME_CONTEXT.reset(names);CURRENT.reset(token)
    return result,filled
