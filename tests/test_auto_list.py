import json
import os
import sys
import unittest
from datetime import datetime, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# test_user_agents points db at a throwaway database, so it has to be imported first
from test_user_agents import response, db, requests, user_agents

URL = "https://example.com/user_agents.json"


def at(year, month):
    return datetime(year, month, 15, tzinfo=timezone.utc).timestamp()


def served(body, status=200):
    r = response(status)
    r._content = body if isinstance(body, bytes) else json.dumps(body).encode()
    return r


def feeds(firefox="162.0.2", chrome="160.0.8195.45"):
    def get(url, **kwargs):
        if url == user_agents.FIREFOX_FEED:
            return served({"LATEST_FIREFOX_VERSION": firefox})
        if url == user_agents.CHROME_FEED:
            return served({"versions": [{"version": chrome}]})
        return served(["from the file"])
    return get


class AutoListTest(unittest.TestCase):
    def setUp(self):
        user_agents.reset()
        db.set_parameter("user_agents", '["stored"]')
        db.set_parameter("user_agents_url", URL)
        db.set_parameter("user_agents_remote", "")
        db.set_parameter("user_agents_versions", "")
        patcher = mock.patch.object(requests, "get", side_effect=feeds())
        self.get = patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(db.set_parameter, "user_agents_url", "")
        self.addCleanup(db.set_parameter, "user_agents_versions", "")

    def versions_in(self, pool, marker):
        return sorted({int(ua.split(marker)[1].split(".")[0]) for ua in pool if marker in ua})

    def test_current_and_previous_firefox_come_from_mozilla(self):
        pool = user_agents.current_list(now=at(2026, 12))

        self.assertEqual(self.versions_in(pool, "Firefox/"), [161, 162])

    def test_safari_follows_the_yearly_release_in_september(self):
        self.assertEqual(self.versions_in(user_agents.current_list(now=at(2026, 8)), "Version/"), [25, 26])
        user_agents.reset()
        self.assertEqual(self.versions_in(user_agents.current_list(now=at(2026, 10)), "Version/"), [26, 27])
        user_agents.reset()
        self.assertEqual(self.versions_in(user_agents.current_list(now=at(2028, 3)), "Version/"), [27, 28])

    def test_the_file_is_still_part_of_the_pool(self):
        self.assertIn("from the file", user_agents.current_list(now=at(2026, 12)))

    def test_without_a_link_only_the_local_list_is_used_and_nothing_is_asked(self):
        db.set_parameter("user_agents_url", "")

        self.assertEqual(user_agents.current_list(now=at(2026, 12)), ["stored"])
        self.get.assert_not_called()

    def test_last_known_versions_survive_a_feed_outage(self):
        user_agents.current_list(now=at(2026, 12))
        user_agents.reset()
        self.get.side_effect = requests.ConnectionError("down")

        self.assertEqual(self.versions_in(user_agents.current_list(now=at(2026, 12)), "Firefox/"), [161, 162])

    def test_nonsense_from_a_feed_is_ignored(self):
        for bad in ("abc", "5.0", "99999.0", None):
            user_agents.reset()
            db.set_parameter("user_agents_versions", "")
            self.get.side_effect = feeds(firefox=bad)
            self.assertEqual(self.versions_in(user_agents.current_list(now=at(2026, 12)), "Firefox/"), [], bad)

    def test_chrome_is_tried_only_when_everything_else_is_challenged(self):
        pool = user_agents.current_list(now=at(2026, 12))
        self.assertFalse([ua for ua in pool if "Chrome/" in ua])

        for ua in pool + list(user_agents.DEFAULT_USER_AGENTS):
            user_agents.mark_blocked(ua)

        self.assertIn("Chrome/160.0.0.0", user_agents.pick(pool))


if __name__ == "__main__":
    unittest.main()
