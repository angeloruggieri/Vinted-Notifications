"""
Which User-Agent to show Vinted.

Cloudflare challenges some browser identities: at the time of writing, everything claiming to be
Chrome-based (Chrome, Edge, Android) sent from a non-browser client. What gets through changes without
notice, so a challenged User-Agent is set aside for a while and another one is used instead. The list
itself is the `user_agents` parameter, editable from the web interface.
"""

import json
import random
import time

import db

BLOCK_SECONDS = 6 * 3600  # a challenged User-Agent is tried again after this long

_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
_SAFARI = _MAC + " AppleWebKit/605.1.15 (KHTML, like Gecko) Version/{} Safari/605.1.15"
_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS {} like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/{} Mobile/15E148 Safari/604.1"
_FIREFOX = "Mozilla/5.0 ({}; rv:{}.0) Gecko/20100101 Firefox/{}.0"

# All checked against vinted.it in December 2026
DEFAULT_USER_AGENTS = (
    _SAFARI.format("17.0"),
    _SAFARI.format("17.6"),
    _SAFARI.format("18.5"),
    _SAFARI.format("26.0"),
    _IOS.format("16_6", "16.6"),
    _IOS.format("17_6", "17.6"),
    _IOS.format("18_5", "18.5"),
    _IOS.format("18_6", "26.0"),
    "Mozilla/5.0 (iPad; CPU OS 17_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/148.0.0.0 Mobile/15E148 Safari/604.1",
    _FIREFOX.format("Windows NT 10.0; Win64; x64", 140, 140),
    _FIREFOX.format("Windows NT 10.0; Win64; x64", 150, 150),
    _FIREFOX.format("Macintosh; Intel Mac OS X 10.15", 150, 150),
    _FIREFOX.format("X11; Linux x86_64", 150, 150),
)

# The list shipped by the 1.0.5 migration: installations still holding it get the new one
LEGACY_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/536.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.14 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.1.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.5 Mobile/15E147 Safari/604.1",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:112.0) Gecko/20100101 Firefox/111.0",
]

_blocked = {}  # User-Agent -> when it was challenged


def reset():
    _blocked.clear()


def mark_blocked(user_agent, now=None):
    _blocked[user_agent] = time.time() if now is None else now


def usable(user_agent, now=None):
    since = _blocked.get(user_agent)
    return since is None or (time.time() if now is None else now) - since > BLOCK_SECONDS


def pick(configured):
    """A usable User-Agent: from the configured list, else from the built-in one."""
    for pool in (configured, DEFAULT_USER_AGENTS):
        candidates = [ua for ua in pool if usable(ua)]
        if candidates:
            return random.choice(candidates)
    # Everything was challenged (an IP block, more likely than a User-Agent one): start over
    reset()
    return random.choice(list(configured or DEFAULT_USER_AGENTS))


def configured_list():
    try:
        return json.loads(db.get_parameter("user_agents") or "[]")
    except ValueError:
        return []


def upgrade_stored_list():
    """Replace the old default list, which is mostly challenged by now. A customised list is left alone."""
    if configured_list() == LEGACY_USER_AGENTS:
        db.set_parameter("user_agents", json.dumps(list(DEFAULT_USER_AGENTS), indent=4))
