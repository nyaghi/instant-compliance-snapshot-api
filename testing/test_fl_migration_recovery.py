import time
import unittest
from concurrent.futures import Future
from unittest.mock import patch
from urllib.error import HTTPError, URLError

import registry_snapshot_server as cc
from deployment.fl_registry_migration import MigrationCheck
from deployment.state_snapshots import CaptureRun
from testing.test_fl_registry_migration import document


def check_organization(name, ein):
    org = cc.checker.Organization(name, ein)
    alias = name + " Foundation"
    deadline = time.monotonic() + 18
    old = cc.checker.StateResult(name, ein, "FL", "Not Registered", cc.FL_CHECK_A_CHARITY_URL,
                                 success=True, source_note="Legacy lookup completed.")
    with CaptureRun(name, ein, "FL") as run:
        run.fl_query_progress = {"completed": {name: old, alias: old}}
        task = MigrationCheck(cc, run)
        task.names, task.prior_pages, task.deadline = (name, alias), {}, deadline
        for error, expected in [(URLError(TimeoutError()), 3), (ConnectionResetError(), 3),
                                (HTTPError("https://example.invalid", 403, "Forbidden", {}, None), 2),
                                (ValueError("unbound page"), 2)]:
            with patch("deployment.fl_registry_migration.fetch",
                       side_effect=[error, document(alias), document(name)]) as fetch:
                pages = task.search(deadline)
            assert [call.args[1] for call in fetch.call_args_list] == ([name, alias, name] if expected == 3 else [name, alias])
            task.future = Future()
            task.future.set_result(pages)
            result = task.finish(old, org)
            assert result.success == (expected == 3)
            assert old.success and old.source_note == "Legacy lookup completed."
            if not result.success:
                assert name in result.source_note
        with patch("deployment.fl_registry_migration.fetch", side_effect=[TimeoutError(), document(alias)]) as fetch:
            pages = task.search(time.monotonic() + 1)
            assert set(pages) == {alias} and fetch.call_count == 2
        with patch("deployment.fl_registry_migration.fetch", side_effect=[document(name), document(alias)]) as fetch:
            pages = task.search(deadline)
            assert len(pages) == 2 and fetch.call_count == 2


class FloridaRecovery(unittest.TestCase):
    def test_reported_organizations(self):
        check_organization("Project Night Night", "20-2877016")
        check_organization("National Speleological Society", "54-6026867")
