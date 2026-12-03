"""Reads the public pages a business allows, for its own console (spec 2026-12-03).

The model has no web tool. This module lists the pages of an allowed site (from its sitemap),
the model picks at most three from that list, and this module reads them. It only does GET over
https, never leaves the allowed host, never sends anything of the workspace, and treats what it
reads as data. A path that is not in the list is never requested, so a requested address cannot
carry anything the model wanted to send out. Standard library only.
"""

from __future__ import annotations

import hashlib
import html
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from tn_assist.config import load_config
from tn_assist.paths import Workspace
from tn_assist.sanitize import visible_only
from tn_assist.store import read_json, write_json_atomic
from tn_assist.timeutil import parse_iso, utc_iso

CONFIG_KEY = "live_pages"
MAX_SITES = 3
MAX_PAGES = 3
MAX_BYTES = 1_000_000  # a longer answer is read up to here
MAX_PAGE_CHARS = 8000
MAX_LISTED = 120
MAX_CHILD_SITEMAPS = 5
TIMEOUT_SECONDS = 6.0  # one wait on the connection
FETCH_SECONDS = 10.0  # one whole answer, however slowly it drips
STEP_SECONDS = 30.0  # everything one console turn may spend listing, or reading
CHUNK = 65_536
CACHE_TTL = timedelta(hours=1)
FAILURE_TTL = timedelta(minutes=5)  # a site that is down is not waited for at every message

_HOST = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}$")
_PREFIX = re.compile(r"^(/[A-Za-z0-9._~-]+)*/?$")
_PATH = re.compile(r"^/[A-Za-z0-9._~/-]{0,200}$")
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_PRIVATE_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".arpa")

Fetch = Callable[[str], bytes]


class InvalidSite(ValueError):
    """The address is not one this module will read."""


class Unreadable(Exception):
    """A page could not be read; the reason is for the log, not for a person."""


@dataclass(frozen=True)
class LivePage:
    url: str
    text: str  # empty when it could not be read


@dataclass(frozen=True)
class LiveView:
    """What the console model may see: the list of pages and, on the second turn, their text."""

    listed: tuple[str, ...]
    pages: tuple[LivePage, ...] = ()
    asked: bool = False


def parse_site(raw: str) -> str:
    """``https://host[/prefix]`` of a public name, or :class:`InvalidSite`."""
    try:
        parts = urlsplit(raw.strip())
        host = (parts.hostname or "").lower()
    except ValueError as error:
        raise InvalidSite("the address is not valid") from error
    if parts.scheme != "https":
        raise InvalidSite("only https addresses are read")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise InvalidSite("the address may not carry a user, a query or a fragment")
    try:
        port = parts.port
    except ValueError as error:
        raise InvalidSite("the port is not valid") from error
    if port is not None:
        raise InvalidSite("the address may not name a port")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise InvalidSite("use the name of the site, not a number")
    if not _HOST.match(host) or host.endswith(_PRIVATE_SUFFIXES):
        raise InvalidSite("use the public name of a site, such as https://docs.example.com")
    if not _PREFIX.match(parts.path) or ".." in parts.path.split("/"):
        raise InvalidSite("the path of the address is not valid")
    return urlunsplit(("https", host, parts.path.rstrip("/"), "", ""))


def sites(ws: Workspace) -> list[str]:
    """The allowed sites of this workspace; anything stored that no longer passes is ignored."""
    stored = load_config(ws).get(CONFIG_KEY, [])
    found: list[str] = []
    for raw in stored if isinstance(stored, list) else []:
        try:
            found.append(parse_site(str(raw)))
        except InvalidSite:
            continue
    return found[:MAX_SITES]


class _SameHostOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Any:
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if new.scheme != "https" or new.netloc.lower() != old.netloc.lower():
            raise Unreadable("redirected to another address")
        code = 307 if code == 308 else code
        return super().redirect_request(req, fp, code, msg, headers, newurl)

    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_302


#: IPv6 that DNS64 builds for a site that only has IPv4: the last 32 bits are that address.
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
#: Where the public IPv6 internet is.
_GLOBAL_UNICAST = ipaddress.ip_network("2000::/3")


def _is_public(address: str) -> bool:
    """Whether a connection to ``address`` stays on the public internet. An IPv6 address that
    carries an IPv4 one is judged by that one, or refused when the carrying is a tunnel."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip in _NAT64:
            ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        elif ip not in _GLOBAL_UNICAST or ip.sixtofour is not None or ip.teredo is not None:
            return False
    return ip.is_global and not ip.is_multicast


def public_addresses(host: str, port: int) -> list[str]:
    """What ``host`` resolves to, when every one of them is an address of the public internet.

    A name can be pointed at this computer or its network after it was allowed, so the check is on
    the address and the connection goes to the address that was checked.
    """
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(str(entry[4][0]) for entry in found))
    if not all(map(_is_public, addresses)):
        raise Unreadable("not a public address")
    if not addresses:
        raise Unreadable("no address")
    return addresses


class _PublicConnection(http.client.HTTPSConnection):
    def connect(self) -> None:
        tunnel = getattr(self, "_tunnel_host", None)
        if tunnel:  # a proxy of this computer connects: the name is still checked here first
            public_addresses(tunnel, getattr(self, "_tunnel_port", None) or 443)
            super().connect()
            return
        failure: OSError | None = None
        for address in public_addresses(self.host, self.port):
            try:
                plain = socket.create_connection((address, self.port), self.timeout)
            except OSError as error:
                failure = error
                continue
            context = ssl.create_default_context()  # the certificate must be of the name
            self.sock = context.wrap_socket(plain, server_hostname=self.host)
            return
        raise failure or OSError("no address")


class _PublicOnly(urllib.request.HTTPSHandler):
    def https_open(self, req: urllib.request.Request) -> Any:
        return self.do_open(_PublicConnection, req)


def http_get(url: str) -> bytes:
    """One GET over https, bounded in size and, as a whole, in time.

    The deadline is around everything (name, connection, headers, redirects, body): a server that
    sends one byte now and then passes every per-wait limit. The abandoned thread ends with the
    connection and holds nothing of the runner.
    """
    if urlsplit(url).scheme != "https":
        raise Unreadable("not https")
    done: list[bytes] = []
    failed: list[Exception] = []

    def run() -> None:
        try:
            done.append(_fetch(url))
        except Exception as error:  # carried to the caller, whatever it is
            failed.append(error)

    worker = threading.Thread(target=run, name="tn-assist-live", daemon=True)
    worker.start()
    worker.join(FETCH_SECONDS)
    if done:
        return done[0]
    if not failed:
        raise Unreadable("too slow")
    error = failed[0]
    if isinstance(error, Unreadable):
        raise error
    raise Unreadable(type(error).__name__) from error


def _fetch(url: str) -> bytes:
    """The request itself, with no cookie and no header of the workspace."""
    opener = urllib.request.build_opener(_SameHostOnly(), _PublicOnly())
    request = urllib.request.Request(url, headers={"User-Agent": "tn-assist", "Accept": "text/*"})
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310 - https only
        if response.status != 200:
            raise Unreadable(f"status {response.status}")
        body = _bounded(response)
    if b"\x00" in body[:2000]:
        raise Unreadable("not text")
    return body


def _bounded(response: Any) -> bytes:
    """At most ``MAX_BYTES``, and never for longer than ``FETCH_SECONDS``."""
    until = time.monotonic() + FETCH_SECONDS
    chunks: list[bytes] = []
    size = 0
    while size < MAX_BYTES:
        chunk = response.read1(min(CHUNK, MAX_BYTES - size))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
        if time.monotonic() > until:
            raise Unreadable("too slow")
    return b"".join(chunks)


def _cached(ws: Workspace, url: str, now: datetime, fetch: Fetch, until: float) -> str:
    """The text at ``url``, from the cache while it is fresh, and a stale copy if reading fails."""
    path = ws.path("cache", "live", f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.json")
    stored = read_json(path, {})
    entry = stored if isinstance(stored, dict) else {}
    body = entry.get("body")
    if isinstance(body, str) and _younger(entry.get("at"), now, CACHE_TTL):
        return body
    failed = _younger(entry.get("failed_at"), now, FAILURE_TTL)
    if not failed and time.monotonic() < until:
        try:
            fresh = fetch(url).decode("utf-8", errors="replace")
        except Unreadable:
            write_json_atomic(path, {**entry, "url": url, "failed_at": utc_iso(now)})
        else:
            write_json_atomic(path, {"url": url, "at": utc_iso(now), "body": fresh})
            return fresh
    if isinstance(body, str):
        return body
    raise Unreadable("not read")


def _younger(stamp: object, now: datetime, age: timedelta) -> bool:
    try:
        return isinstance(stamp, str) and now - parse_iso(stamp) < age
    except (ValueError, TypeError):
        return False


def _same_site(url: str, site: str) -> str | None:
    """``url`` when it is a plain page of ``site``, else ``None``."""
    try:
        got, base = urlsplit(url), urlsplit(site)
    except ValueError:
        return None
    if got.scheme != "https" or got.netloc.lower() != base.netloc or got.query or got.fragment:
        return None
    if not _PATH.match(got.path or "/") or ".." in got.path.split("/"):
        return None
    if base.path and got.path != base.path and not got.path.startswith(base.path + "/"):
        return None
    return urlunsplit(("https", base.netloc, got.path or "/", "", ""))


def _same_host(url: str, site: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc.lower() == urlsplit(site).netloc


def _sitemap_urls(ws: Workspace, site: str, now: datetime, fetch: Fetch, until: float) -> list[str]:
    host = urlunsplit(("https", urlsplit(site).netloc, "", "", ""))
    for name in ("/sitemap-index.xml", "/sitemap.xml"):
        try:
            body = _cached(ws, host + name, now, fetch, until)
        except Unreadable:
            continue
        found = _LOC.findall(body)
        if "<sitemapindex" in body:
            pages: list[str] = []
            for child in found[:MAX_CHILD_SITEMAPS]:
                if not _same_host(child, site):
                    continue
                try:
                    pages += _LOC.findall(_cached(ws, child, now, fetch, until))
                except Unreadable:
                    continue
            found = pages
        return [url for raw in found if (url := _same_site(raw, site))]
    return []


def _of_language(urls: list[str], lang: str) -> list[str]:
    """A site that keeps English under ``/en/`` and another language at the root: one of the two."""
    english = [u for u in urls if urlsplit(u).path.startswith("/en/")]
    other = [u for u in urls if not urlsplit(u).path.startswith("/en/")]
    if english and other:
        return english if lang == "en" else other
    return urls


def open_view(ws: Workspace, now: datetime, fetch: Fetch = http_get) -> LiveView | None:
    """The pages the console may ask for, or ``None`` when none is allowed or readable."""
    allowed = sites(ws)
    if not allowed:
        return None
    lang = "en" if load_config(ws).get("lang") == "en" else "pt"
    listed: list[str] = []
    until = time.monotonic() + STEP_SECONDS
    for site in allowed:
        try:
            listed += _of_language(sorted(set(_sitemap_urls(ws, site, now, fetch, until))), lang)
        except Exception:  # whatever a site sends, the console turn goes on without it
            continue
    unique = list(dict.fromkeys(listed))[:MAX_LISTED]
    return LiveView(tuple(unique)) if unique else None


_SKIP = frozenset(
    {"script", "style", "nav", "aside", "footer", "svg", "noscript", "template", "header"}
)
_BLOCK = frozenset(
    {"p", "div", "section", "article", "li", "ul", "ol", "tr", "table", "pre", "br", "main"}
    | {f"h{n}" for n in range(1, 7)}
)
_TAG_NAME = re.compile(r"/?([A-Za-z][A-Za-z0-9-]*)")
_TAG_STOP = re.compile(r"""[>"']""")


def _tag_end(page: str, start: int) -> int:
    """The position of the ``>`` that closes the tag opened before ``start``, or -1."""
    at = start
    while True:
        found = _TAG_STOP.search(page, at)
        if found is None:
            return -1
        if found.group() == ">":
            return found.start()
        close = page.find(found.group(), found.end())
        if close < 0:
            return -1
        at = close + 1


def _words(page: str) -> tuple[str, str, str]:
    """(title, all the words, the words of ``<main>``). One pass, forward only."""
    title: list[str] = []
    every: list[str] = []
    main: list[str] = []
    in_main = in_title = 0
    at = 0
    size = len(page)

    def keep(text: str) -> None:
        if in_title:
            title.append(text)
            return
        every.append(text)
        if in_main:
            main.append(text)

    while at < size:
        opening = page.find("<", at)
        if opening < 0:
            keep(page[at:])
            break
        keep(page[at:opening])
        after = page[opening + 1 : opening + 2]
        if page.startswith("<!--", opening):
            close = page.find("-->", opening + 4)
            at = size if close < 0 else close + 3
            continue
        if after in ("!", "?"):
            close = page.find(">", opening + 2)
            at = size if close < 0 else close + 1
            continue
        named = _TAG_NAME.match(page, opening + 1)
        if named is None:
            keep("<")
            at = opening + 1
            continue
        end = _tag_end(page, named.end())
        if end < 0:
            break
        tag, closing = named.group(1).lower(), after == "/"
        at = end + 1
        if tag in _SKIP and not closing and page[end - 1] != "/":
            # everything up to its own closing tag is left out, whatever it holds
            # searched in the page itself: a lowered copy can have another length
            close_tag = re.compile(f"</{tag}", re.IGNORECASE).search(page, at)
            if close_tag is None:
                break
            at = close_tag.start()
            continue
        if tag == "title":
            in_title = 0 if closing else 1
        elif tag == "main":
            in_main = max(0, in_main - 1) if closing else in_main + 1
        if tag in _BLOCK:
            keep("\n")
    return "".join(title), "".join(every), "".join(main)


def page_text(page: str) -> str:
    """The title and the readable words of a page, one block per line, cut at the limit."""
    title, every, main = _words(page)
    body = visible_only(html.unescape(main if main.strip() else every))
    lines = [" ".join(line.split()) for line in body.splitlines()]
    text = "\n".join(line for line in lines if line)
    heading = " ".join(visible_only(html.unescape(title)).split())
    full = f"{heading}\n{text}" if heading else text
    return full if len(full) <= MAX_PAGE_CHARS else full[:MAX_PAGE_CHARS] + "\n[cut]"


def _listed_address(view: LiveView, wanted: str) -> str | None:
    """The listed address a request names, as it is or by its path; anything else is nothing."""
    wanted = wanted.strip()
    if wanted in view.listed:
        return wanted
    if wanted.startswith("/"):
        return next((url for url in view.listed if urlsplit(url).path == wanted), None)
    return None


def read_pages(
    ws: Workspace,
    view: LiveView,
    wanted: tuple[str, ...],
    now: datetime,
    fetch: Fetch = http_get,
) -> LiveView:
    """The view after a request: the text of the asked pages that are listed, at most three."""
    found = (_listed_address(view, w) for w in wanted)
    chosen = list(dict.fromkeys(url for url in found if url))[:MAX_PAGES]
    pages = []
    until = time.monotonic() + STEP_SECONDS
    for url in chosen:
        try:
            pages.append(LivePage(url, page_text(_cached(ws, url, now, fetch, until))))
        except Exception:  # unreadable for any reason is said as unreadable, never raised
            pages.append(LivePage(url, ""))
    return LiveView(view.listed, tuple(pages), asked=True)
