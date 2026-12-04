"""Polite client for the OSRS Wiki MediaWiki API.

Etiquette baked in: an identifying User-Agent, a minimum interval between requests, gzip,
`maxlag`, bounded retries that honour Retry-After, and batched revision lookups so that unchanged
pages are never fetched twice (see build_catalog.CachedWiki).
"""
from __future__ import annotations

import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable

API_URL = "https://oldschool.runescape.wiki/api.php"
WIKI_BASE = "https://oldschool.runescape.wiki/w/"
USER_AGENT = (
    "osrs-session-planner/1.0 (https://github.com/ejub-has/osrs-session-planner; "
    "contact via GitHub issues; builds a static data snapshot, throttled)"
)

# A fetch function takes (url, headers) and returns (status, response_headers, body_bytes).
Fetch = Callable[[str, dict[str, str]], tuple[int, dict[str, str], bytes]]


class WikiError(RuntimeError):
    pass


def default_fetch(url: str, headers: dict[str, str]) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:  # noqa: S310 (fixed https hosts)
            body = resp.read()
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            status = resp.status
    except urllib.error.HTTPError as err:
        body = err.read()
        hdrs = {k.lower(): v for k, v in err.headers.items()}
        status = err.code
    if hdrs.get("content-encoding") == "gzip":
        body = gzip.decompress(body)
    return status, hdrs, body


def wiki_url(title: str, anchor: str | None = None) -> str:
    path = urllib.parse.quote(title.replace(" ", "_"), safe="()_/:',!-")
    return WIKI_BASE + path + (f"#{urllib.parse.quote(anchor, safe='_-')}" if anchor else "")


class WikiClient:
    def __init__(
        self,
        fetch: Fetch = default_fetch,
        min_interval: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        api_url: str = API_URL,
        user_agent: str = USER_AGENT,
        max_attempts: int = 4,
    ) -> None:
        self._fetch = fetch
        self._min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._api_url = api_url
        self._ua = user_agent
        self._max_attempts = max_attempts
        self._last = -1e9
        self.requests_made = 0

    def _throttle(self) -> None:
        wait = self._min_interval - (self._clock() - self._last)
        if wait > 0:
            self._sleep(wait)
        self._last = self._clock()

    def get_json(self, params: dict[str, Any]) -> dict[str, Any]:
        query = {"format": "json", "formatversion": "2", "maxlag": "5", **params}
        url = f"{self._api_url}?{urllib.parse.urlencode(query)}"
        headers = {"User-Agent": self._ua, "Accept-Encoding": "gzip", "Accept": "application/json"}
        last_problem = "no attempt made"
        for attempt in range(1, self._max_attempts + 1):
            self._throttle()
            self.requests_made += 1
            status, hdrs, body = self._fetch(url, headers)
            if status == 200:
                try:
                    data = json.loads(body.decode("utf-8"))
                except ValueError as err:
                    raise WikiError(f"Non-JSON response from the wiki API: {err}") from err
                error = data.get("error")
                if error and error.get("code") == "maxlag":
                    last_problem = "server lag (maxlag)"
                    self._sleep(min(30.0, 5.0 * attempt))
                    continue
                if error:
                    raise WikiError(f"Wiki API error {error.get('code')}: {error.get('info')}")
                return data
            if status in (429, 502, 503, 504):
                retry_after = hdrs.get("retry-after", "")
                delay = float(retry_after) if retry_after.replace(".", "", 1).isdigit() else 5.0 * attempt
                last_problem = f"HTTP {status}"
                self._sleep(min(60.0, delay))
                continue
            raise WikiError(f"Wiki API returned HTTP {status}")
        raise WikiError(f"Gave up after {self._max_attempts} attempts ({last_problem})")

    def parse_page(self, title: str, section: int | None = None) -> dict[str, Any] | None:
        """Rendered HTML of a page (or just its lead with section=0). None if the page does not exist."""
        params: dict[str, Any] = {
            "action": "parse", "page": title, "prop": "text|revid", "redirects": "1",
            "disablelimitreport": "1", "disableeditsection": "1", "disabletoc": "1",
        }
        if section is not None:
            params["section"] = str(section)
        try:
            data = self.get_json(params)
        except WikiError as err:
            if "missingtitle" in str(err):
                return None
            raise
        parsed = data.get("parse")
        if not parsed:
            return None
        return {"title": parsed.get("title", title), "revid": parsed.get("revid"), "html": parsed.get("text", "")}

    def revisions(self, titles: list[str]) -> dict[str, int | None]:
        """Latest revision id per requested title (None for missing pages), 50 titles per request."""
        out: dict[str, int | None] = {}
        for start in range(0, len(titles), 50):
            batch = titles[start:start + 50]
            data = self.get_json({"action": "query", "prop": "info", "titles": "|".join(batch), "redirects": "1"})
            query = data.get("query", {})
            alias: dict[str, str] = {}
            for item in query.get("normalized", []) + query.get("redirects", []):
                alias[item["from"]] = item["to"]
            by_title = {p["title"]: (None if p.get("missing") else p.get("lastrevid")) for p in query.get("pages", [])}
            for requested in batch:
                resolved = requested
                for _ in range(3):
                    resolved = alias.get(resolved, resolved)
                out[requested] = by_title.get(resolved)
        return out
