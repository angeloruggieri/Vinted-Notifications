import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# test_user_agents points db at a throwaway database, so it has to be imported first
from test_user_agents import FakeVinted, RealSession, API, response, db, requests, user_agents, Requester

URL = "https://example.com/user_agents.json"
GOOD = "Mozilla/5.0 (Macintosh) remote"


def served(body, status=200):
    r = response(status)
    r._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return r


class RemoteListTest(unittest.TestCase):
    def setUp(self):
        user_agents.reset()
        db.set_parameter("user_agents", '["stored"]')
        db.set_parameter("user_agents_url", URL)
        db.set_parameter("user_agents_remote", "")
        patcher = mock.patch.object(requests, "get", return_value=served([GOOD]))
        self.get = patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(db.set_parameter, "user_agents_url", "")
        # this class is about the downloaded file alone: the generated entries are tested in test_auto_list
        for name, value in (("generated", []), ("refresh_versions", None)):
            auto = mock.patch.object(user_agents, name, return_value=value)
            auto.start()
            self.addCleanup(auto.stop)

    def test_remote_list_is_used_instead_of_the_stored_one(self):
        self.assertEqual(user_agents.current_list(now=1000), [GOOD])

    def test_without_a_link_nothing_is_downloaded(self):
        db.set_parameter("user_agents_url", "")

        self.assertEqual(user_agents.current_list(now=1000), ["stored"])
        self.get.assert_not_called()

    def test_downloaded_once_then_again_after_the_refresh_interval(self):
        user_agents.current_list(now=1000)
        user_agents.current_list(now=1100)
        self.assertEqual(self.get.call_count, 1)

        user_agents.current_list(now=1000 + user_agents.REFRESH_SECONDS + 1)
        self.assertEqual(self.get.call_count, 2)

    def test_a_block_brings_the_next_download_forward_but_not_every_time(self):
        user_agents.current_list(now=1000)

        user_agents.refresh_remote(force=True, now=1001)
        self.assertEqual(self.get.call_count, 1)

        user_agents.refresh_remote(force=True, now=1000 + user_agents.RETRY_SECONDS + 1)
        self.assertEqual(self.get.call_count, 2)

    def test_the_last_download_survives_a_restart_without_network(self):
        user_agents.current_list(now=1000)
        user_agents.reset()
        self.get.side_effect = requests.ConnectionError("down")

        self.assertEqual(user_agents.current_list(now=2000), [GOOD])

    def test_bad_content_is_ignored(self):
        bad = [served(b"<html>"), served({"a": 1}), served([]), served([1, 2]), served(["x\r\nHost: evil"]),
               served([GOOD], status=404), served(b"[" + b" " * 70000 + b"]")]
        for answer in bad:
            user_agents.reset()
            self.get.return_value = answer
            self.assertEqual(user_agents.current_list(now=1000), ["stored"], answer.content[:30])

    def test_plain_http_links_are_refused(self):
        db.set_parameter("user_agents_url", "http://example.com/list.json")

        self.assertEqual(user_agents.current_list(now=1000), ["stored"])
        self.get.assert_not_called()

    def test_changing_the_link_drops_the_list_of_the_old_one(self):
        user_agents.current_list(now=1000)
        db.set_parameter("user_agents_url", "https://example.com/other.json")
        self.get.side_effect = requests.ConnectionError("down")

        self.assertEqual(user_agents.current_list(now=1001), ["stored"])

    def test_a_blocked_request_picks_up_a_newly_published_list(self):
        user_agents.current_list()
        self.get.return_value = served(["fresh"])
        blocked = [GOOD, "stored"] + list(user_agents.DEFAULT_USER_AGENTS)
        vinted = FakeVinted(blocked=blocked)
        with mock.patch.object(requests, "Session", vinted.session):
            req = Requester()
            with mock.patch.object(user_agents, "RETRY_SECONDS", 0):
                self.assertEqual(req.get(API).status_code, 200)

        self.assertEqual(vinted.gets, [GOOD, "fresh"])


class DefaultLinkTest(unittest.TestCase):
    def setUp(self):
        conn = db.sqlite3.connect(db.DB_PATH)
        conn.execute("DELETE FROM parameters WHERE key='user_agents_url'")
        conn.commit()
        conn.close()
        self.addCleanup(db.set_parameter, "user_agents_url", "")

    def test_set_for_installations_on_a_shipped_list(self):
        db.set_parameter("user_agents", json.dumps(user_agents.LEGACY_USER_AGENTS))

        user_agents.upgrade_stored_list()

        self.assertEqual(db.get_parameter("user_agents_url"), user_agents.DEFAULT_URL)

    def test_left_empty_for_a_custom_list(self):
        db.set_parameter("user_agents", '["my own"]')

        user_agents.upgrade_stored_list()

        self.assertEqual(db.get_parameter("user_agents_url"), "")

    def test_a_link_cleared_by_the_user_stays_cleared(self):
        db.set_parameter("user_agents", json.dumps(list(user_agents.DEFAULT_USER_AGENTS)))
        db.set_parameter("user_agents_url", "")

        user_agents.upgrade_stored_list()

        self.assertEqual(db.get_parameter("user_agents_url"), "")


if __name__ == "__main__":
    unittest.main()
