"""
Which User-Agent to show Vinted.

Cloudflare challenges some browser identities: at the time of writing, everything claiming to be
Chrome-based (Chrome, Edge, Android) sent from a non-browser client. What gets through changes without
notice, so a challenged User-Agent is set aside for a while and another one is used instead.

Nothing here needs upkeep: current User-Agents are generated (Firefox and Chrome versions from the
vendors' feeds, Safari's from the date, since Apple releases one a year, numbered after the next year).
A list downloaded from `user_agents_url` is added to them, for anything the generator cannot foresee.
With an empty link only the `user_agents` parameter is used and nothing is downloaded.
"""

import json
import random
import time
from datetime import datetime, timezone

import requests

import db
from logger import get_logger

logger = get_logger(__name__)

DEFAULT_URL = "https://raw.githubusercontent.com/angeloruggieri/Vinted-Notifications/user-agents/user_agents.json"
REFRESH_SECONDS = 6 * 3600  # how often the remote list is downloaded again
RETRY_SECONDS = 15 * 60  # soonest it is asked for again when a User-Agent gets challenged
MAX_BYTES = 64 * 1024
FIREFOX_FEED = "https://product-details.mozilla.org/1.0/firefox_versions.json"
CHROME_FEED = "https://versionhistory.googleapis.com/v1/chrome/platforms/win/channels/stable/versions?pageSize=1"
VERSIONS_SECONDS = 24 * 3600  # how often the vendors are asked for their latest version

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

_WINDOWS = "Windows NT 10.0; Win64; x64"
_APPLE = (
    _SAFARI,
    _IOS.replace("OS {}", "OS 18_6"),  # Safari froze the OS version it reports
    "Mozilla/5.0 (iPad; CPU OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/{} Mobile/15E148 Safari/604.1",
)
_CHROME = "Mozilla/5.0 ({}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{}.0.0.0 Safari/537.36"

# The list shipped by the 1.0.5 migration: installations still holding it get the new one
LEGACY_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/536.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.14 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.1.0.0 Safari/537.36",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 16_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.5 Mobile/15E147 Safari/604.1",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:112.0) Gecko/20100101 Firefox/111.0",
]

_blocked = {}  # User-Agent -> when it was challenged
_attempts = {}  # link -> when this process last tried to download it


def reset():
    _blocked.clear()
    _attempts.clear()


def mark_blocked(user_agent, now=None):
    _blocked[user_agent] = time.time() if now is None else now


def usable(user_agent, now=None):
    since = _blocked.get(user_agent)
    return since is None or (time.time() if now is None else now) - since > BLOCK_SECONDS


def pick(configured):
    """A usable User-Agent: from the given list, else the built-in one, else a Chrome one."""
    # Chrome is challenged today; it is the last resort in case that ever turns around
    for pool in (configured, DEFAULT_USER_AGENTS, _chrome()):
        candidates = [ua for ua in pool if usable(ua)]
        if candidates:
            return random.choice(candidates)
    # Everything was challenged (an IP block, more likely than a User-Agent one): start over
    _blocked.clear()
    return random.choice(list(configured or DEFAULT_USER_AGENTS))


def configured_list():
    try:
        return json.loads(db.get_parameter("user_agents") or "[]")
    except ValueError:
        return []


def _link():
    url = (db.get_parameter("user_agents_url") or "").strip()
    return url if url.startswith("https://") else ""


def _is_list_of_user_agents(value):
    return (
        isinstance(value, list)
        and 0 < len(value) <= 100
        and all(isinstance(ua, str) and 0 < len(ua) <= 400 and ua.isascii() and ua.isprintable() for ua in value)
    )


def _downloaded(url):
    """The last list successfully downloaded from this link."""
    try:
        cached = json.loads(db.get_parameter("user_agents_remote") or "{}")
        return cached["list"] if cached["url"] == url else []
    except (ValueError, KeyError, TypeError):
        return []


def refresh_remote(force=False, now=None):
    """Download the remote list if it is due. `force`: a User-Agent was just challenged, don't wait as long."""
    url = _link()
    if not url:
        return
    now = time.time() if now is None else now
    last = _attempts.get(url)
    if last is not None and now - last < (RETRY_SECONDS if force else REFRESH_SECONDS):
        return
    _attempts[url] = now
    try:
        with requests.get(url, timeout=10, stream=True) as response:
            response.raise_for_status()
            body = b""
            for chunk in response.iter_content(8192):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise ValueError("file too large")
        fresh = json.loads(body)
        if not _is_list_of_user_agents(fresh):
            raise ValueError("not a JSON array of User-Agent strings")
        db.set_parameter("user_agents_remote", json.dumps({"url": url, "list": fresh}))
    except (requests.RequestException, ValueError) as e:
        logger.warning(f"Could not download the User-Agent list from {url}: {e}")


def _versions():
    """Latest major version of each browser, as last heard from its vendor."""
    try:
        stored = json.loads(db.get_parameter("user_agents_versions") or "{}")
        return {k: v for k, v in stored.items() if isinstance(v, int)}
    except (ValueError, AttributeError):
        return {}


def refresh_versions(now=None):
    now = time.time() if now is None else now
    last = _attempts.get("versions")
    if last is not None and 0 <= now - last < VERSIONS_SECONDS:
        return
    _attempts["versions"] = now
    versions = _versions()
    for name, url, read in (
        ("firefox", FIREFOX_FEED, lambda data: data["LATEST_FIREFOX_VERSION"]),
        ("chrome", CHROME_FEED, lambda data: data["versions"][0]["version"]),
    ):
        try:
            with requests.get(url, timeout=10) as response:
                response.raise_for_status()
                major = int(str(read(response.json())).split(".")[0])
            if not 100 <= major <= 999:
                raise ValueError(f"implausible version {major}")
            versions[name] = major
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e:
            logger.warning(f"Could not get the latest {name} version: {e}")
    db.set_parameter("user_agents_versions", json.dumps(versions))


def generated(now=None):
    """User-Agents of the current and previous browser versions."""
    today = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc)
    safari = today.year - (1999 if today.month >= 10 else 2000)
    agents = [template.format(f"{v}.0") for v in (safari, safari - 1) for template in _APPLE]
    firefox = _versions().get("firefox")
    if firefox:
        agents += [
            _FIREFOX.format(platform, v, v)
            for v in (firefox, firefox - 1)
            for platform in (_WINDOWS, "Macintosh; Intel Mac OS X 10.15", "X11; Linux x86_64")
        ]
    return agents


def _chrome():
    major = _versions().get("chrome")
    return [_CHROME.format(p, major) for p in (_WINDOWS, "Macintosh; Intel Mac OS X 10_15_7")] if major else []


def current_list(now=None):
    """The User-Agents to choose from."""
    url = _link()
    if not url:
        return configured_list()
    refresh_remote(now=now)
    refresh_versions(now=now)
    listed = _downloaded(url) or configured_list()
    return listed + [ua for ua in generated(now) if ua not in listed]


def upgrade_stored_list():
    """
    Replace the old default list, which is mostly challenged by now, and set the download link.

    A customised list is left alone and gets no link, or the download would take its place.
    """
    stored = configured_list()
    shipped = stored in (LEGACY_USER_AGENTS, list(DEFAULT_USER_AGENTS))
    if stored == LEGACY_USER_AGENTS:
        db.set_parameter("user_agents", json.dumps(list(DEFAULT_USER_AGENTS), indent=4))
    if db.get_parameter("user_agents_url") is None:  # an emptied link stays empty
        db.set_parameter("user_agents_url", DEFAULT_URL if shipped else "")
