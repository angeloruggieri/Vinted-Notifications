import json
import proxies
import sys
import os
import db
import requests
from requests.exceptions import HTTPError

# Add the parent directory to sys.path to import logger
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from logger import get_logger
from pyVintedVN.settings import Urls
from pyVintedVN import user_agents

# Get logger for this module
logger = get_logger(__name__)


class Requester:
    """
    A class for handling HTTP requests to Vinted.

    This class manages session headers, cookies, and provides methods for making
    HTTP requests with retry logic for handling authentication issues.

    Since September 2026 the catalogue lives on api.vinted.<tld>/svc-catalogue and
    requires a bearer token. The token is the `access_token_web` cookie handed out
    by the www host on any plain request, so no account or API key is needed.
    """

    def __init__(self, debug=False):
        """
        Initialize the Requester with default headers and session.

        Sets up the request headers with a randomly selected User-Agent,
        initializes the session, and configures default settings.

        Args:
            debug (bool, optional): Whether to print debug messages. Defaults to False.
        """

        # Add the parent directory to sys.path to import db
        sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        import db

        self.locale = "www.vinted.fr"
        self.VINTED_AUTH_URL = f"https://{self.locale}/"
        self.MAX_RETRIES = 3
        self.MAX_ATTEMPTS = 6  # requests spent on one call while looking for a User-Agent that passes
        self.user_agent = None
        self.session = requests.Session()
        self.debug = debug
        self._refresh_headers()

        if self.debug:
            logger.debug(f"Using User-Agent: {self.HEADER['User-Agent']}")

    def _refresh_headers(self):
        """
        Rebuild the session headers.

        The User-Agent is kept for as long as it passes; a new one is picked from the
        database list only when there is none yet or the current one was challenged.

        No explicit Host header is set: requests derives it from the URL, which
        matters now that auth (www.vinted.<tld>) and data (api.vinted.<tld>) live
        on two different hosts.
        """
        default_headers_json = db.get_parameter("default_headers")
        default_headers = (
            json.loads(default_headers_json) if default_headers_json else {}
        )

        if not self.user_agent or not user_agents.usable(self.user_agent):
            self.user_agent = user_agents.pick(user_agents.current_list())

        self.HEADER = {"User-Agent": self.user_agent, **(default_headers or {})}
        self.session.headers.update(self.HEADER)

    def rotate(self, blocked=True):
        """
        Start over as a different browser: new session, new User-Agent, new cookies.

        Args:
            blocked (bool, optional): Set the current User-Agent aside for a while.
        """
        previous = self.user_agent
        if blocked:
            user_agents.mark_blocked(previous)
            user_agents.refresh_remote(force=True)
        configured = user_agents.current_list()
        self.user_agent = user_agents.pick([ua for ua in configured if ua != previous])
        self.session = requests.Session()
        self._refresh_headers()
        proxies.configure_proxy(self.session)
        self.set_cookies()

    def set_locale(self, locale):
        """
        Set the locale of the requester.

        Updates the authentication URL and headers to use the specified locale.

        Args:
            locale (str): The locale domain to use (e.g., 'www.vinted.fr', 'www.vinted.de')
        """
        self.locale = locale
        self.VINTED_AUTH_URL = f"https://{locale}/"
        self._refresh_headers()
        if self.debug:
            logger.debug(
                f"Locale set to {locale} with User-Agent: {self.HEADER['User-Agent']}"
            )

    def get_api_host(self):
        """
        Return the API host matching the current locale.

        'www.vinted.nl' becomes 'api.vinted.nl'. Locales that do not carry the
        'www.' prefix simply get 'api.' prepended.

        Returns:
            str: The host serving the catalogue API.
        """
        locale = self.locale
        if locale.startswith(Urls.VINTED_AUTH_HOST_PREFIX):
            locale = locale[len(Urls.VINTED_AUTH_HOST_PREFIX) :]
        return f"{Urls.VINTED_API_HOST_PREFIX}{locale}"

    def _auth_headers(self):
        """
        Build the per-request authentication headers for the catalogue API.

        Returns:
            dict: Authorization and anonymous-id headers, plus a Referer the API expects.
        """
        headers = {
            "Accept": "application/json",
            "Referer": self.VINTED_AUTH_URL,
            "Origin": self.VINTED_AUTH_URL.rstrip("/"),
        }
        token = self.session.cookies.get("access_token_web")
        anon_id = self.session.cookies.get("anon_id")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if anon_id:
            headers["x-anon-id"] = anon_id
        return headers

    def get(self, url, params=None):
        """
        Make a GET request with retry logic.

        A rejected token (401) is renewed once. If the request is still rejected, or
        Cloudflare challenges it (403), it is retried with a different User-Agent.

        Args:
            url (str): The URL to request
            params (dict, optional): Query parameters for the request

        Returns:
            requests.Response: The response object; the last one received if none succeeded

        Raises:
            requests.RequestException: If the request itself cannot be made
        """

        # Set a random proxy for this request
        proxy_configured = proxies.configure_proxy(self.session)
        if self.debug and proxy_configured:
            logger.debug(f"Using proxy: {self.session.proxies}")

        # The API is token-gated, so make sure we hold one before the first call.
        if not self.session.cookies.get("access_token_web"):
            self.set_cookies()

        refreshed = False
        failures = 0
        for attempt in range(1, self.MAX_ATTEMPTS + 1):
            with self.session.get(
                url, params=params, headers=self._auth_headers()
            ) as response:
                status = response.status_code
                if status == 200:
                    return response
                if attempt == self.MAX_ATTEMPTS:
                    break
                if status == 401 and not refreshed:
                    refreshed = True
                    self.set_cookies()
                elif status in (401, 403):
                    # A challenge, or no token at all, is about who we claim to be
                    blocked = bool(
                        response.headers.get("Cf-Mitigated")
                        or not self.session.cookies.get("access_token_web")
                    )
                    logger.warning(
                        f"Request rejected ({status}), switching User-Agent ({attempt}/{self.MAX_ATTEMPTS})"
                    )
                    self.rotate(blocked=blocked)
                    refreshed = False
                else:
                    failures += 1
                    if failures >= self.MAX_RETRIES:
                        break

        if response.status_code in (401, 403):
            logger.error(
                f"Received {response.status_code} error for URL: {url} with every User-Agent tried\n"
                f"Response headers: {dict(response.headers)}"
            )
        return response

    def post(self, url, params=None):
        """
        Make a POST request.

        Args:
            url (str): The URL to request
            params (dict, optional): Parameters for the request

        Returns:
            requests.Response: The response object if successful

        Raises:
            HTTPError: If the request fails
        """
        # Set a random proxy for this request
        proxy_configured = proxies.configure_proxy(self.session)
        if self.debug and proxy_configured:
            logger.debug(f"Using proxy: {self.session.proxies}")

        response = self.session.post(url, params)
        response.raise_for_status()
        return response

    def set_cookies(self):
        """
        Reset and fetch new cookies for authentication.

        Clears the current session cookies and makes a HEAD request to the Vinted
        www host, which hands back both `access_token_web` (the API bearer token)
        and `anon_id`. HEAD is enough and avoids downloading the ~2MB homepage.
        """
        self.session.cookies.clear_session_cookies()
        try:
            self.session.head(self.VINTED_AUTH_URL)
            if not self.session.cookies.get("access_token_web"):
                logger.warning(
                    f"No access_token_web cookie returned by {self.VINTED_AUTH_URL}"
                )
            elif self.debug:
                logger.debug("Cookies set!")
        except Exception:
            if self.debug:
                logger.error(
                    "There was an error fetching cookies for vinted", exc_info=True
                )

    def update_cookies(self, cookies: dict):
        """
        Update the session cookies with the provided dictionary.

        Args:
            cookies (dict): Dictionary of cookies to update
        """
        self.session.cookies.update(cookies)
        if self.debug:
            logger.debug(f"Cookies manually updated ({len(cookies)} cookies received)")

    # Alias for backward compatibility
    setLocale = set_locale
    setCookies = set_cookies


# Singleton instance of the Requester class
requester = Requester()
