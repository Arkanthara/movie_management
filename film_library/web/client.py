# SPDX-FileCopyrightText: 2026 Michel Jean Joseph Donnet
# SPDX-License-Identifier: MIT
"""A polite HTTP client, used for Wikipedia and the TV channel websites.

One request at a time with a pause between two requests to the same site, "Retry-After" obeyed, slower
rhythm after a "429 Too Many Requests", and a clear exception when a site keeps refusing so that the
caller can stop and keep what it has (callers cache every answer).
"""

import random
import time
import urllib.error
import urllib.parse
import urllib.request
from email.utils import parsedate_to_datetime
from typing import NamedTuple

from film_library import USER_AGENT


class RateLimited(Exception):
    """The site keeps answering "too many requests": stop, wait, run again later."""


class Blocked(Exception):
    """The site refuses our requests (403 / 401)."""


class Unreachable(Exception):
    """No Internet, or the site does not answer."""


class Response(NamedTuple):
    status: int
    url: str  # final URL, after redirects
    body: bytes


def _retry_after(error: urllib.error.HTTPError) -> float | None:
    value = error.headers.get("Retry-After") if error.headers else None
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError):
            return None


class PoliteClient:
    def __init__(
        self,
        min_delay: float = 2.0,
        jitter: float = 0.4,
        max_tries: int = 4,
        max_wait: float = 300.0,
        user_agent: str = USER_AGENT,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        self.min_delay, self.jitter, self.max_tries, self.max_wait = min_delay, jitter, max_tries, max_wait
        self.user_agent, self._sleep, self._clock = user_agent, sleep, clock
        self._last: dict[str, float] = {}  # site -> time of the last request
        self.requests = 0  # number of requests sent

    def _pause(self, site: str) -> None:
        wait = self._last.get(site, -1e9) + self.min_delay + random.uniform(0, self.jitter) - self._clock()
        if wait > 0:
            self._sleep(wait)

    def request(
        self, url: str, data: bytes | None = None, timeout: float = 30, read: bool = True, headers: dict | None = None
    ) -> Response:
        """GET (or POST if data) with pauses and retries. 404 / 410 are normal answers (status returned)."""
        site = urllib.parse.urlsplit(url).netloc
        for attempt in range(1, self.max_tries + 1):
            self._pause(site)
            self._last[site] = self._clock()
            self.requests += 1
            request = urllib.request.Request(url, data=data, headers={"User-Agent": self.user_agent, **(headers or {})})
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    return Response(response.status, response.geturl(), response.read() if read else b"")
            except urllib.error.HTTPError as error:
                code = error.code
                if code in (404, 410):
                    return Response(code, url, b"")
                if code in (401, 403):
                    raise Blocked(f"{site} refuses the request (HTTP {code})") from error
                if code in (429, 503) or code >= 500:
                    if code == 429:
                        self.min_delay = min(self.min_delay * 2, 30.0)  # slow down for the rest of the run
                    if attempt == self.max_tries:
                        raise RateLimited(f"{site} answers HTTP {code} (too many requests)") from error
                    wait = _retry_after(error)
                    self._sleep(min(self.max_wait, wait if wait is not None else 20.0 * 2 ** (attempt - 1)))
                    continue
                return Response(code, url, b"")
            except OSError as error:
                if attempt == self.max_tries:
                    raise Unreachable(f"{site}: {error}") from error
                self._sleep(min(self.max_wait, 5.0 * attempt))
        raise Unreachable(site)  # not reached
