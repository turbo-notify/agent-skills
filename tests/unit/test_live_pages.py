"""The console reads allowed public pages, and nothing else (spec 2026-12-03, D1 to D4)."""

from __future__ import annotations

import http.client
import io
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from tests.support import factories as f
from tests.support.fakes import FakeHarness
from tests.support.workspace import make_workspace
from tests.unit.test_console_keeps_replies import Rig
from tn_assist import live
from tn_assist.cli import main
from tn_assist.config import load_config, save_config
from tn_assist.paths import Workspace

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
SITE = "https://docs.example.com"
PRICING = f"{SITE}/numbers/billing/"
PAGE = (
    b"<html><head><title>Billing | Docs</title><script>var secret=1</script></head><body>"
    b"<nav>Menu of everything</nav><main><h1>Billing</h1><p>An extra number costs 10 a month.</p>"
    b"<aside>On this page</aside></main><footer>Footer words</footer></body></html>"
)
INDEX = (
    f"<sitemapindex><sitemap><loc>{SITE}/sitemap-0.xml</loc></sitemap>"
    "<sitemap><loc>https://elsewhere.example.net/sitemap.xml</loc></sitemap>"
    "<sitemap><loc>http://docs.example.com/plain.xml</loc></sitemap></sitemapindex>"
)
URLS = (
    PRICING,
    f"{SITE}/guides/quickstart/",
    f"{SITE}/en/numbers/billing/",
    f"{SITE}/search?q=1",
    "https://elsewhere.example.net/page/",
    "http://docs.example.com/plain/",
)
SITEMAP = "<urlset>" + "".join(f"<url><loc>{u}</loc></url>" for u in URLS) + "</urlset>"


class Web:
    def __init__(self, **pages: bytes) -> None:
        self.pages = {
            f"{SITE}/sitemap-index.xml": INDEX.encode(),
            f"{SITE}/sitemap-0.xml": SITEMAP.encode(),
            PRICING: PAGE,
        }
        self.asked: list[str] = []
        self.down = False

    def __call__(self, url: str) -> bytes:
        self.asked.append(url)
        if self.down or url not in self.pages:
            raise live.Unreadable("status 404")
        return self.pages[url]


def allowed(tmp_path: Path, *sites: str, lang: str = "pt") -> Workspace:
    ws = make_workspace(tmp_path)
    save_config(ws, {**load_config(ws), "lang": lang, live.CONFIG_KEY: list(sites or (SITE,))})
    return ws


@pytest.mark.parametrize(
    "address",
    [
        "http://docs.example.com",
        "https://127.0.0.1",
        "https://[::1]",
        "https://localhost",
        "https://printer.local",
        "https://app.internal",
        "https://intranet",
        "https://docs.example.com:8443",
        "https://user@docs.example.com",
        "https://docs.example.com/?a=1",
        "https://docs.example.com/#a",
        "https://docs.example.com/a/../b",
        "ftp://docs.example.com",
    ],
)
def test_only_a_public_https_site_is_accepted(address: str) -> None:
    with pytest.raises(live.InvalidSite):
        live.parse_site(address)


def test_a_site_is_stored_without_its_trailing_slash() -> None:
    assert live.parse_site("https://Docs.Example.com/") == SITE
    assert live.parse_site(f"{SITE}/en/") == f"{SITE}/en"


def test_no_allowed_site_means_no_request_at_all(tmp_path: Path) -> None:
    web = Web()
    assert live.open_view(make_workspace(tmp_path), NOW, web) is None
    assert web.asked == []


def test_the_list_holds_the_pages_of_the_site_in_the_workspace_language(tmp_path: Path) -> None:
    web = Web()
    view = live.open_view(allowed(tmp_path), NOW, web)
    assert view is not None
    assert view.listed == (f"{SITE}/guides/quickstart/", PRICING)
    assert not any("elsewhere" in url for url in web.asked)  # another host is never asked
    assert all(url.startswith("https://") for url in web.asked)
    english = live.open_view(allowed(tmp_path / "en", lang="en"), NOW, Web())
    assert english is not None and english.listed == (f"{SITE}/en/numbers/billing/",)


def test_a_site_with_a_path_lists_only_what_is_under_it(tmp_path: Path) -> None:
    view = live.open_view(allowed(tmp_path, f"{SITE}/guides"), NOW, Web())
    assert view is not None and view.listed == (f"{SITE}/guides/quickstart/",)


def test_only_listed_pages_are_requested_and_at_most_three(tmp_path: Path) -> None:
    ws, web = allowed(tmp_path), Web()
    view = live.LiveView(tuple(f"{SITE}/p{n}/" for n in range(5)))
    web.asked.clear()
    read = live.read_pages(
        ws,
        view,
        (
            f"{SITE}/p0/?leak=5511999990000",
            "https://elsewhere.example.net/p0/",
            "/p0/../secret",
            "/p1/",
            f"{SITE}/p2/",
            "/p3/",
            "/p4/",
        ),
        NOW,
        web,
    )
    assert web.asked == [f"{SITE}/p1/", f"{SITE}/p2/", f"{SITE}/p3/"]
    assert read.asked and [p.url for p in read.pages] == web.asked
    assert all(p.text == "" for p in read.pages)  # none of them exists: said, never raised


def test_the_words_of_the_main_part_are_kept_and_nothing_else(tmp_path: Path) -> None:
    ws, web = allowed(tmp_path), Web()
    read = live.read_pages(ws, live.LiveView((PRICING,)), ("/numbers/billing/",), NOW, web)
    text = read.pages[0].text
    assert text.startswith("Billing | Docs")
    assert "An extra number costs 10 a month." in text
    for noise in ("secret", "Menu of everything", "On this page", "Footer words"):
        assert noise not in text


def test_a_long_page_is_cut(tmp_path: Path) -> None:
    long = live.page_text("<main><p>" + "word " * 5000 + "</p></main>")
    assert len(long) <= live.MAX_PAGE_CHARS + 6 and long.endswith("[cut]")


def test_a_page_is_cached_for_an_hour_and_a_stale_copy_survives_an_outage(tmp_path: Path) -> None:
    ws, web = allowed(tmp_path), Web()
    view = live.LiveView((PRICING,))
    live.read_pages(ws, view, (PRICING,), NOW, web)
    live.read_pages(ws, view, (PRICING,), NOW + timedelta(minutes=59), web)
    assert web.asked == [PRICING]
    web.down = True
    later = live.read_pages(ws, view, (PRICING,), NOW + timedelta(hours=3), web)
    assert web.asked == [PRICING, PRICING] and "10 a month" in later.pages[0].text


class _Response(io.BytesIO):
    status = 200


def _serves(monkeypatch: pytest.MonkeyPatch, response: _Response) -> None:
    class Opener:
        def open(self, request: object, timeout: float) -> _Response:
            return response

    monkeypatch.setattr(live.urllib.request, "build_opener", lambda *a: Opener())


def test_a_large_answer_is_read_up_to_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    _serves(monkeypatch, _Response(b"x" * (live.MAX_BYTES + 10)))
    assert len(live.http_get(PRICING)) == live.MAX_BYTES


def test_something_that_is_not_text_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    _serves(monkeypatch, _Response(b"%PDF\x00\x01\x02"))
    with pytest.raises(live.Unreadable):
        live.http_get(PRICING)


def test_a_server_that_drips_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    class Drip(_Response):
        def read1(self, size: int | None = -1) -> bytes:
            return b"x"

    clock = iter(range(0, 1000, 4))
    monkeypatch.setattr(live.time, "monotonic", lambda: float(next(clock)))
    _serves(monkeypatch, Drip())
    with pytest.raises(live.Unreadable, match="too slow"):
        live.http_get(PRICING)


@pytest.mark.parametrize(
    "target", ["https://elsewhere.example.net/x", "http://docs.example.com/x", "file:///etc/passwd"]
)
def test_a_redirect_never_leaves_the_host(target: str) -> None:
    request = live.urllib.request.Request(PRICING)
    with pytest.raises(live.Unreadable):
        live._SameHostOnly().redirect_request(request, None, 302, "Found", {}, target)


def _answer(**more: object) -> str:
    return json.dumps({"reply": None, **more})


def test_the_console_reads_what_it_asked_for_and_answers_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = Web()
    monkeypatch.setattr(live, "http_get", web)
    monkeypatch.setattr("tn_assist.runner.open_view", lambda ws, now: live.open_view(ws, now, web))
    monkeypatch.setattr(
        "tn_assist.runner.read_pages",
        lambda ws, view, wanted, now: live.read_pages(ws, view, wanted, now, web),
    )
    rig = Rig(tmp_path, live_pages=[SITE])
    harness = FakeHarness(
        _answer(read_pages=["/numbers/billing/"]),
        json.dumps({"reply": f"10 por mês: {PRICING}", "read_pages": ["/guides/quickstart/"]}),
    )
    rig.administrator_says("Quanto custa um número extra?", harness)
    first, second = (child.stdin for child in harness.children)
    assert "## Pages you may read" in first and "/numbers/billing/" in first
    assert '"read_pages"' in first and "An extra number costs" not in first
    assert "## Pages you read" in second and "An extra number costs 10 a month." in second
    assert "<web_page_" in second and '"read_pages"' not in second
    assert [s[2] for s in rig.api.sends if s[1] == f.OWNER] == [f"10 por mês: {PRICING}"]
    assert f"{SITE}/guides/quickstart/" not in web.asked  # a second request is not followed


def test_asking_again_instead_of_answering_ends_in_an_honest_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = Web()
    monkeypatch.setattr("tn_assist.runner.open_view", lambda ws, now: live.open_view(ws, now, web))
    monkeypatch.setattr(
        "tn_assist.runner.read_pages",
        lambda ws, view, wanted, now: live.read_pages(ws, view, wanted, now, web),
    )
    rig = Rig(tmp_path, live_pages=[SITE])
    harness = FakeHarness(
        _answer(read_pages=["/numbers/billing/"]), _answer(read_pages=["/numbers/billing/"])
    )
    rig.administrator_says("Quanto custa?", harness)
    assert len(harness.children) == 2
    sent = [s[2] for s in rig.api.sends if s[1] == f.OWNER]
    assert sent == [
        "Não consegui consultar as páginas agora. Nada foi alterado. Tente de novo em instantes."
    ]


def test_without_a_site_the_console_is_told_it_cannot_read_pages(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    harness = rig.administrator_says("Olhe a documentação", FakeHarness())
    prompt = harness.children[0].stdin
    assert "You cannot read web pages for this answer" in prompt
    assert "## Pages you may read" not in prompt and '"read_pages"' not in prompt


def test_a_customer_turn_reads_a_page_before_answering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = Web()
    monkeypatch.setattr("tn_assist.runner.open_view", lambda ws, now: live.open_view(ws, now, web))
    monkeypatch.setattr(
        "tn_assist.runner.read_pages",
        lambda ws, view, wanted, now: live.read_pages(ws, view, wanted, now, web),
    )
    rig = Rig(tmp_path, live_pages=[SITE])
    raw = f.inbound_text(preview="Quanto custa?", created_at=rig._stamp())
    rig.api.add(raw)
    rig.api.texts[raw["data"]["id"]] = "Quanto custa?"
    seen: list[str] = []

    def answer(child: Any) -> str:
        seen.append(child.stdin)
        if len(seen) == 1:
            return json.dumps({"reply": None, "escalate": None, "read_pages": [listed[0]]})
        return json.dumps({"reply": "Segundo a documentação, funciona assim."})

    listed = live.open_view(rig.ws, rig.at, web).listed
    rig.cycle(answer)
    assert len(seen) == 2
    assert "Pages you may read" in seen[0]
    assert "Pages you read" in seen[1]


def test_a_customer_turn_without_allowed_pages_mentions_none(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    raw = f.inbound_text(preview="Quanto custa?", created_at=rig._stamp())
    rig.api.add(raw)
    rig.api.texts[raw["data"]["id"]] = "Quanto custa?"
    harness = rig.cycle(FakeHarness())
    assert "Pages you" not in harness.children[0].stdin
    assert "read_pages" not in harness.children[0].stdin


def test_the_command_line_sets_the_sites(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ws = make_workspace(tmp_path)

    def run(*args: str) -> tuple[int, dict[str, object]]:
        code = main(["live-pages", *args], base=tmp_path, org=f.ORG, number=f.NUM)
        return code, json.loads(capsys.readouterr().out)

    assert run("list")[1]["live_pages"] == []
    assert run("add", f"{SITE}/")[1]["live_pages"] == [SITE]
    assert run("add", SITE)[1]["live_pages"] == [SITE]
    code, refused = run("add", "https://127.0.0.1")
    assert code != 0 and refused["ok"] is False
    assert load_config(ws)[live.CONFIG_KEY] == [SITE]
    assert run("remove", SITE)[1]["live_pages"] == []


@pytest.mark.parametrize("error", [OSError("reset"), http.client.IncompleteRead(b"")])
def test_a_broken_connection_is_only_unreadable(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    class Opener:
        def open(self, request: object, timeout: float) -> _Response:
            raise error

    monkeypatch.setattr(live.urllib.request, "build_opener", lambda *a: Opener())
    with pytest.raises(live.Unreadable):
        live.http_get(PRICING)
    with pytest.raises(live.Unreadable):
        live.http_get("http://docs.example.com/plain/")


@pytest.mark.parametrize(
    "page",
    [
        "<![spam[ x ]]>words",
        "<![ x",
        "<a " * 50_000,
        "<!--" * 50_000,
        "<script>" * 30_000,
        '<p title="' * 30_000,
        "< " * 100_000,
        "</" * 100_000,
    ],
)
def test_no_page_can_raise_or_stall_the_reader(page: str) -> None:
    started = time.monotonic()
    live.page_text(page)
    assert time.monotonic() - started < 5


def test_the_reader_keeps_text_around_unusual_markup() -> None:
    text = live.page_text(
        '<title>T &amp; U</title><main><p data-a="x > y">price &lt; 10</p>'
        "<svg/><p>2 < 3\u200b</p><!-- hidden --><br/>end\U000e0041</main>"
    )
    assert text == "T & U\nprice < 10\n2 < 3\nend"


def test_a_malformed_sitemap_or_address_breaks_nothing(tmp_path: Path) -> None:
    web = Web()
    web.pages[f"{SITE}/sitemap-0.xml"] = (
        f"<urlset><url><loc>https://[</loc></url><url><loc>{PRICING}</loc></url></urlset>".encode()
    )
    web.pages[f"{SITE}/sitemap-index.xml"] = (
        f"<sitemapindex><loc>https://[</loc><loc>{SITE}/sitemap-0.xml</loc></sitemapindex>".encode()
    )
    view = live.open_view(allowed(tmp_path), NOW, web)
    assert view is not None and view.listed == (PRICING,)
    with pytest.raises(live.InvalidSite):
        live.parse_site("https://[abc")

    def explodes(url: str) -> bytes:
        raise RuntimeError("anything")

    assert live.open_view(allowed(tmp_path / "x"), NOW, explodes) is None
    read = live.read_pages(allowed(tmp_path / "y"), view, (PRICING,), NOW, explodes)
    assert [p.text for p in read.pages] == [""]


def test_a_site_that_is_down_is_not_asked_again_for_a_few_minutes(tmp_path: Path) -> None:
    ws, web = allowed(tmp_path), Web()
    web.down = True
    assert live.open_view(ws, NOW, web) is None
    first = len(web.asked)
    assert live.open_view(ws, NOW + timedelta(minutes=2), web) is None
    assert len(web.asked) == first
    web.down = False
    assert live.open_view(ws, NOW + timedelta(minutes=6), web) is not None


def test_one_turn_never_spends_more_than_its_time_on_a_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = Web()
    clock = iter([0.0, *([live.STEP_SECONDS + 1] * 50)])
    monkeypatch.setattr(live.time, "monotonic", lambda: next(clock))
    assert live.open_view(allowed(tmp_path), NOW, web) is None
    assert web.asked == []


def test_a_redirect_308_on_the_same_host_is_followed() -> None:
    request = live.urllib.request.Request(PRICING)
    followed = live._SameHostOnly().redirect_request(
        request, None, 308, "Moved", {}, f"{SITE}/other/"
    )
    assert followed is not None and followed.full_url == f"{SITE}/other/"
    assert live._SameHostOnly.http_error_308 is not None


def test_an_empty_reply_with_a_request_still_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web = Web()
    monkeypatch.setattr("tn_assist.runner.open_view", lambda ws, now: live.open_view(ws, now, web))
    monkeypatch.setattr(
        "tn_assist.runner.read_pages",
        lambda ws, view, wanted, now: live.read_pages(ws, view, wanted, now, web),
    )
    rig = Rig(tmp_path, live_pages=[SITE])
    harness = FakeHarness(
        json.dumps({"reply": "  ", "read_pages": ["/numbers/billing/"]}),
        json.dumps({"reply": "10 por mês"}),
    )
    rig.administrator_says("Quanto custa?", harness)
    assert len(harness.children) == 2
    assert [s[2] for s in rig.api.sends if s[1] == f.OWNER] == ["10 por mês"]


@pytest.mark.parametrize("stuck_in", ["open", "read"])
def test_the_whole_fetch_has_a_deadline_wherever_it_stalls(
    monkeypatch: pytest.MonkeyPatch, stuck_in: str
) -> None:
    release = threading.Event()

    class Stalled(_Response):
        def read1(self, size: int | None = -1) -> bytes:
            release.wait(5)
            return b""

    class Opener:
        def open(self, request: object, timeout: float) -> _Response:
            if stuck_in == "open":  # as while a server drips its headers or a redirect
                release.wait(5)
            return Stalled(b"x")

    monkeypatch.setattr(live, "FETCH_SECONDS", 0.2)
    monkeypatch.setattr(live.urllib.request, "build_opener", lambda *a: Opener())
    started = time.monotonic()
    try:
        with pytest.raises(live.Unreadable, match="too slow"):
            live.http_get(PRICING)
        assert time.monotonic() - started < 2
    finally:
        release.set()


@pytest.mark.parametrize("letters", [1, 12, 30])
def test_a_letter_that_grows_when_lowered_loses_nothing(letters: int) -> None:
    page = f"<main><p>{'İ' * letters}</p><STYLE>x</style><script>y</SCRIPT><p>PRICE 10</p></main>"
    assert live.page_text(page) == f"{'İ' * letters}\nPRICE 10"


def _resolves_to(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    def getaddrinfo(host: str, port: int, **kwargs: object) -> list[tuple[object, ...]]:
        return [(2, 1, 6, "", (address, port)) for address in addresses]

    monkeypatch.setattr(live.socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize(
    "addresses",
    [
        ("127.0.0.1",),
        ("10.0.0.5",),
        ("192.168.1.10",),
        ("169.254.169.254",),
        ("100.64.0.1",),
        ("0.0.0.0",),
        ("224.0.0.1",),
        ("::1",),
        ("fe80::1%en0",),
        ("fd00::1",),
        ("::ffff:127.0.0.1",),
        ("64:ff9b::7f00:1",),  # NAT64 of 127.0.0.1
        ("64:ff9b::a00:5",),  # NAT64 of 10.0.0.5
        ("64:ff9b:1::5db8:d822",),  # NAT64 of a local network
        ("2002:7f00:1::",),  # 6to4 of 127.0.0.1
        ("2001:0:4136:e378:8000:63bf:3fff:fdd2",),  # Teredo
        ("::7f00:1",),
        ("93.184.216.34", "127.0.0.1"),
    ],
)
def test_a_name_that_points_inside_is_never_connected(
    monkeypatch: pytest.MonkeyPatch, addresses: tuple[str, ...]
) -> None:
    connected: list[object] = []
    _resolves_to(monkeypatch, *addresses)
    monkeypatch.setattr(live.socket, "create_connection", lambda *a: connected.append(a))
    monkeypatch.setattr(live.urllib.request, "getproxies", dict)
    with pytest.raises(live.Unreadable, match="not a public address"):
        live.http_get(PRICING)
    assert connected == []


def test_the_connection_goes_to_the_address_that_was_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connected: list[tuple[str, int]] = []

    def create_connection(target: tuple[str, int], timeout: float) -> None:
        connected.append(target)
        raise OSError("stop here")

    _resolves_to(monkeypatch, "93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946")
    monkeypatch.setattr(live.socket, "create_connection", create_connection)
    monkeypatch.setattr(live.urllib.request, "getproxies", dict)
    with pytest.raises(live.Unreadable):
        live.http_get(PRICING)
    assert connected == [("93.184.216.34", 443), ("2606:2800:220:1:248:1893:25c8:1946", 443)]


@pytest.mark.parametrize("address", ["93.184.216.34", "64:ff9b::5db8:d822", "2606:4700::1111"])
def test_public_addresses_stay_readable(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    _resolves_to(monkeypatch, address)
    assert live.public_addresses("docs.example.com", 443) == [address]


@pytest.mark.parametrize(("address", "tunnels"), [("127.0.0.1", 0), ("93.184.216.34", 1)])
def test_a_proxy_is_asked_only_for_a_public_name(
    monkeypatch: pytest.MonkeyPatch, address: str, tunnels: int
) -> None:
    asked: list[object] = []
    _resolves_to(monkeypatch, address)
    monkeypatch.setattr(live.http.client.HTTPSConnection, "connect", lambda self: asked.append(1))
    connection = live._PublicConnection("proxy.local", 3128)
    connection.set_tunnel("docs.example.com", 443)
    if tunnels:
        connection.connect()
    else:
        with pytest.raises(live.Unreadable):
            connection.connect()
    assert len(asked) == tunnels
