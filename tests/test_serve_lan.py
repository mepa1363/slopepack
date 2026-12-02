"""`slopepack serve --lan` (M2-09): read-only packaged viewer behind a token and a Host check."""

import http.client
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from slopepack.serve import bootstrap_html, lan_url, make_server

TOKEN = "t0ken-for-tests-0123456789abcdef"
INDEX = b"<!doctype html><title>pack</title><p>owner data 51.0447</p>"


@pytest.fixture()
def server(tmp_path: Path) -> Iterator[tuple[int, Path]]:
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "index.html").write_bytes(INDEX)
    (pack / "terrain.bin").write_bytes(b"\x00\x01\x02")
    (tmp_path / "project.yaml").write_text("secret: 1\n")
    httpd = make_server(pack, "127.0.0.1", 0, TOKEN, extra_hosts=("192.168.1.20",))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        yield httpd.server_address[1], pack
    finally:
        httpd.shutdown()
        httpd.server_close()


def _request(
    port: int,
    method: str,
    path: str,
    headers: dict[str, str] | None = None,
    host: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    h = dict(headers or {})
    conn.putrequest(method, path, skip_host=True)
    conn.putheader("Host", host or f"127.0.0.1:{port}")
    for k, v in h.items():
        conn.putheader(k, v)
    conn.putheader("Content-Length", "0")
    conn.endheaders()
    resp = conn.getresponse()
    body = resp.read()
    out = (resp.status, {k.lower(): v for k, v in resp.getheaders()}, body)
    conn.close()
    return out


def test_a_wrong_token_is_403_and_a_missing_one_too(server) -> None:
    port, _ = server
    assert _request(port, "GET", "/pack/index.html", {"X-Slopepack-Token": "nope"})[0] == 403
    assert _request(port, "GET", "/pack/index.html")[0] == 403
    assert _request(port, "GET", "/pack/index.html", {"Cookie": "slopepack=nope"})[0] == 403


def test_the_right_token_serves_the_pack_bytes(server) -> None:
    port, _ = server
    status, headers, body = _request(port, "GET", "/pack/index.html", {"X-Slopepack-Token": TOKEN})
    assert (status, body) == (200, INDEX)
    assert headers["cache-control"] == "no-store"
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "no-referrer"


def test_the_auth_call_sets_a_strict_http_only_cookie_that_then_serves_the_sidecar(server) -> None:
    port, _ = server
    status, headers, _ = _request(port, "GET", "/_auth", {"X-Slopepack-Token": TOKEN})
    assert status == 204
    cookie = headers["set-cookie"]
    assert (
        TOKEN not in cookie
        and "slopepack=" in cookie
        and "HttpOnly" in cookie
        and "SameSite=Strict" in cookie
    )
    assert _request(port, "GET", "/_auth", {"X-Slopepack-Token": "nope"})[0] == 403
    pair = cookie.split(";")[0]
    assert _request(port, "GET", "/pack/terrain.bin", {"Cookie": pair})[2] == b"\x00\x01\x02"


@pytest.mark.parametrize(
    "method", ["POST", "PUT", "DELETE", "PATCH", "OPTIONS", "PROPFIND", "TRACE"]
)
@pytest.mark.parametrize("path", ["/", "/pack/index.html", "/x"])
def test_any_write_method_is_405_even_with_the_right_token(server, method, path) -> None:
    port, _ = server
    status, headers, _ = _request(port, method, path, {"X-Slopepack-Token": TOKEN})
    assert status == 405
    assert headers["allow"] == "GET, HEAD"


def test_a_wrong_host_is_403_even_with_the_right_token(server) -> None:
    port, _ = server
    for host in ("evil.example", f"evil.example:{port}", f"192.168.1.99:{port}"):
        assert (
            _request(port, "GET", "/pack/index.html", {"X-Slopepack-Token": TOKEN}, host)[0] == 403
        )
    # the LAN address the server was told about is allowed
    ok = _request(
        port, "GET", "/pack/index.html", {"X-Slopepack-Token": TOKEN}, f"192.168.1.20:{port}"
    )
    assert ok[0] == 200


def test_the_bootstrap_page_holds_no_token_and_no_pack_data(server) -> None:
    port, _ = server
    status, _, body = _request(port, "GET", "/")
    assert status == 200
    assert TOKEN.encode() not in body and b"owner data" not in body
    assert b"location.hash" in body and b"replaceState" in body
    assert body == bootstrap_html().encode()


def test_paths_outside_the_pack_and_directories_are_not_served(server) -> None:
    port, _ = server
    auth = {"X-Slopepack-Token": TOKEN}
    for path in (
        "/pack/../project.yaml",
        "/pack/%2e%2e/project.yaml",
        "/pack/",
        "/pack",
        "/project.yaml",
    ):
        assert _request(port, "GET", path, auth)[0] in (403, 404), path


def test_the_url_carries_the_token_in_the_fragment_only() -> None:
    url = lan_url("192.168.1.20", 8765, TOKEN)
    assert url == f"http://192.168.1.20:8765/#token={TOKEN}"
    assert "?" not in url


def test_head_has_no_body_and_the_right_length(server) -> None:
    port, _ = server
    status, headers, body = _request(port, "HEAD", "/pack/index.html", {"X-Slopepack-Token": TOKEN})
    assert (status, body, headers["content-length"]) == (200, b"", str(len(INDEX)))


def test_cli_without_a_pack_exits_1(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from slopepack.cli import app

    result = CliRunner().invoke(app, ["serve", "--lot", str(tmp_path)])
    assert result.exit_code == 1


def test_a_real_browser_opens_the_pack_in_standards_mode_without_leaking_the_token(
    tmp_path: Path,
) -> None:
    sync_api = pytest.importorskip("playwright.sync_api")
    pack = tmp_path / "pack"
    pack.mkdir()
    (pack / "data.txt").write_text("sidecar-ok")
    (pack / "index.html").write_text(
        "<!doctype html><html><head><title>p</title></head><body><script>"
        "fetch('data.txt').then(r=>r.text()).then(t=>{document.title=t})</script></body></html>"
    )
    httpd = make_server(pack, "127.0.0.1", 0, TOKEN)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    port = httpd.server_address[1]
    seen: list[tuple[str, str]] = []
    try:
        with sync_api.sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.on("request", lambda r: seen.append((r.url, r.headers.get("referer", ""))))
            page.goto(f"http://127.0.0.1:{port}/#token={TOKEN}")
            page.wait_for_function("document.title === 'sidecar-ok'")
            assert page.evaluate("document.compatMode") == "CSS1Compat"
            assert page.evaluate("location.hash") == ""
            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert not [1 for url, ref in seen if TOKEN in url or TOKEN in ref]
