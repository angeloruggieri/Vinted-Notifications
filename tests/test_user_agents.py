import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

import db

# Never touch the real database: everything runs against a throwaway one.
_TMP = tempfile.mkdtemp()
db.DB_PATH = os.path.join(_TMP, "test.db")
_conn = sqlite3.connect(db.DB_PATH)
_conn.execute("CREATE TABLE parameters (key TEXT PRIMARY KEY, value TEXT)")
_conn.commit()
_conn.close()

from pyVintedVN import user_agents
from pyVintedVN.requester import Requester

RealSession = requests.Session
API = "https://api.vinted.it/svc-catalogue/items"


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


def response(status, headers=None):
    r = requests.Response()
    r.status_code = status
    r.headers.update(headers or {})
    r._content = b""
    r._content_consumed = True
    return r


class FakeVinted:
    """Stands in for requests.Session: challenges the User-Agents listed in `blocked`."""

    def __init__(self, blocked=(), api_statuses=()):
        self.blocked = set(blocked)
        self.api_statuses = list(api_statuses)
        self.gets = []

    def session(self):
        fake, real = self, RealSession()

        def head(url, **kwargs):
            if real.headers["User-Agent"] in fake.blocked:
                return response(403, {"Cf-Mitigated": "challenge"})
            real.cookies.set("access_token_web", "token")
            return response(200)

        def get(url, **kwargs):
            ua = real.headers["User-Agent"]
            fake.gets.append(ua)
            if ua in fake.blocked:
                return response(403, {"Cf-Mitigated": "challenge"})
            return response(fake.api_statuses.pop(0) if fake.api_statuses else 200)

        real.head, real.get = head, get
        return real


class RotationTest(unittest.TestCase):
    def setUp(self):
        user_agents.reset()
        db.set_parameter("user_agents_url", "")  # these tests never download
        self.addCleanup(setattr, requests, "Session", RealSession)

    def requester(self, configured, **fake):
        db.set_parameter("user_agents", json.dumps(configured))
        vinted = FakeVinted(**fake)
        requests.Session = vinted.session
        return Requester(), vinted

    def test_blocked_user_agent_is_replaced_within_the_same_request(self):
        req, vinted = self.requester(["bad", "good"], blocked=["bad"])
        req.user_agent = "bad"
        req.session.headers["User-Agent"] = "bad"

        self.assertEqual(req.get(API).status_code, 200)
        self.assertEqual(vinted.gets, ["bad", "good"])

    def test_blocked_user_agent_is_not_picked_again(self):
        user_agents.mark_blocked("bad")

        picks = {user_agents.pick(["bad", "good"]) for _ in range(50)}

        self.assertEqual(picks, {"good"})

    def test_blocked_user_agent_is_retried_after_a_while(self):
        user_agents.mark_blocked("bad", now=1000)

        later = 1000 + user_agents.BLOCK_SECONDS + 1

        self.assertTrue(user_agents.usable("bad", now=later))
        self.assertFalse(user_agents.usable("bad", now=1001))

    def test_built_in_list_is_used_when_every_configured_one_is_blocked(self):
        user_agents.mark_blocked("bad")

        self.assertIn(user_agents.pick(["bad"]), user_agents.DEFAULT_USER_AGENTS)

    def test_working_user_agent_is_kept_across_locale_changes(self):
        req, vinted = self.requester(list(user_agents.DEFAULT_USER_AGENTS))
        first = req.user_agent

        for locale in ["www.vinted.it", "www.vinted.fr"] * 5:
            req.set_locale(locale)
            self.assertEqual(req.session.headers["User-Agent"], first)

    def test_expired_token_is_refreshed_without_discarding_the_user_agent(self):
        req, vinted = self.requester(["a", "b"], api_statuses=[401, 200])
        first = req.user_agent

        self.assertEqual(req.get(API).status_code, 200)
        self.assertEqual(vinted.gets, [first, first])
        self.assertTrue(user_agents.usable(first))

    def test_gives_back_the_last_response_when_everything_is_blocked(self):
        everyone = ["bad"] + list(user_agents.DEFAULT_USER_AGENTS)
        req, vinted = self.requester(["bad"], blocked=everyone)

        self.assertEqual(req.get(API).status_code, 403)
        self.assertEqual(len(vinted.gets), req.MAX_ATTEMPTS)


class DefaultListTest(unittest.TestCase):
    def test_no_default_uses_the_blocked_chrome_engine(self):
        for ua in user_agents.DEFAULT_USER_AGENTS:
            self.assertNotIn("Chrome/", ua)

    def test_old_default_list_is_replaced(self):
        db.set_parameter("user_agents", json.dumps(user_agents.LEGACY_USER_AGENTS, indent=4))

        user_agents.upgrade_stored_list()

        self.assertEqual(json.loads(db.get_parameter("user_agents")), list(user_agents.DEFAULT_USER_AGENTS))

    def test_custom_list_is_left_alone(self):
        db.set_parameter("user_agents", '["my own"]')

        user_agents.upgrade_stored_list()

        self.assertEqual(db.get_parameter("user_agents"), '["my own"]')


if __name__ == "__main__":
    unittest.main()
