"""Read-only LAN server for the packaged viewer (M2-09).

Serves one lot's `pack/` folder to a phone on the same network. It is GET/HEAD only, checks the
Host header (DNS-rebinding guard) and a bearer token (constant-time compare), and never lists a
directory or leaves `pack/`. The token travels in the URL *fragment* (`#token=...`), which
browsers do not send to servers and do not put in Referer. `/` is a fixed bootstrap page with no
pack data: it reads the fragment, removes it from the address bar, then fetches the pack with the
token in a header.
"""

from __future__ import annotations

import hmac
import secrets
import socket
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

TOKEN_HEADER = "X-Slopepack-Token"
COOKIE_NAME = "slopepack"
LOOPBACK = ("127.0.0.1", "localhost", "[::1]")

_BOOTSTRAP = r"""<!doctype html>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>slopepack</title>
<p id="m">Opening the pack…</p>
<script>
(async () => {
  const m = document.getElementById("m");
  const token = new URLSearchParams(location.hash.slice(1)).get("token");
  history.replaceState(null, "", location.pathname);
  const headers = token ? { "X-Slopepack-Token": token } : {};
  try {
    const auth = token
      ? await fetch("/_auth", { headers, credentials: "same-origin" })
      : { ok: true };
    const res = await fetch("/pack/index.html", { headers, credentials: "same-origin" });
    if (!token && !res.ok) {
      m.textContent = "Open the full link printed by slopepack serve.";
      return;
    }
    if (!auth.ok || !res.ok) {
      m.textContent = "This link is not valid (" + res.status + ").";
      return;
    }
    const html = await res.text();
    document.open();
    const base = '<base href="/pack/">';
    document.write(/<head[^>]*>/i.test(html) ? html.replace(/<head[^>]*>/i, (h) => h + base)
      : html.replace(/^(\s*<!doctype[^>]*>)?/i, (d) => d + base));
    document.close();
  } catch (e) { m.textContent = "Could not reach the server."; }
})();
</script>
"""


def bootstrap_html() -> str:
    return _BOOTSTRAP


def new_token() -> str:
    return secrets.token_urlsafe(24)


def lan_url(host: str, port: int, token: str) -> str:
    return f"http://{host}:{port}/#token={token}"


def lan_address() -> str:
    """The address other devices on the network can reach, or loopback when there is none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # no packet is sent for a UDP connect
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    pack_dir: Path
    token: str
    hosts: frozenset[str]
    sessions: set[str]


class _Handler(BaseHTTPRequestHandler):
    server: _Server
    server_version = "slopepack"
    timeout = 30  # idle sockets cannot hold threads open
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - stdlib name
        return  # no request log: URLs and headers must not leak into terminals or files

    def _send(
        self, status: int, body: bytes = b"", ctype: str = "text/plain", **extra: str
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", extra.pop("size", None) or str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in extra.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        name, _, port = host.rpartition(":") if not host.endswith("]") else (host, "", "")
        if not name:
            name, port = host, ""
        return name in self.server.hosts and port in ("", str(self.server.server_address[1]))

    def _token_ok(self) -> bool:
        given = self.headers.get(TOKEN_HEADER)
        if given is not None:
            return hmac.compare_digest(given.encode(), self.server.token.encode())
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE_NAME and any(
                hmac.compare_digest(v.encode(), sid.encode()) for sid in self.server.sessions
            ):
                return True
        return False

    def _refuse_write(self) -> None:
        self._send(405, b"read-only", Allow="GET, HEAD")

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _refuse_write
    do_PROPFIND = do_MKCOL = do_TRACE = do_CONNECT = _refuse_write  # noqa: N815

    def do_GET(self) -> None:  # noqa: N802 - stdlib name
        if not self._host_ok():
            return self._send(403, b"forbidden host")
        path = unquote(urlsplit(self.path).path)
        if path == "/":
            return self._send(200, _BOOTSTRAP.encode(), "text/html; charset=utf-8")
        if not self._token_ok():
            return self._send(403, b"forbidden")
        if path == "/_auth":
            sid = secrets.token_urlsafe(24)  # the URL token never sits in a cookie
            self.server.sessions.add(sid)
            cookie = f"{COOKIE_NAME}={sid}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400"
            return self._send(204, Set_Cookie=cookie)
        if path.startswith("/pack/"):
            return self._serve_pack(path[len("/pack/") :])
        self._send(404, b"not found")

    do_HEAD = do_GET  # noqa: N815

    def _serve_pack(self, rel: str) -> None:
        parts = rel.split("/")
        if not rel or any(p in ("", ".", "..") or "\\" in p or "\x00" in p for p in parts):
            return self._send(404, b"not found")
        root = self.server.pack_dir.resolve()
        target = (root / rel).resolve()
        if root not in target.parents or not target.is_file():
            return self._send(404, b"not found")
        size = target.stat().st_size
        ctype = {".html": "text/html; charset=utf-8", ".json": "application/json"}.get(
            target.suffix, "application/octet-stream"
        )
        self._send(200, b"" if self.command == "HEAD" else target.read_bytes(), ctype, size=size)


def make_server(
    pack_dir: Path,
    host: str,
    port: int,
    token: str,
    extra_hosts: tuple[str, ...] = (),
) -> _Server:
    httpd = _Server((host, port), _Handler)
    httpd.pack_dir = Path(pack_dir)
    httpd.token = token
    httpd.sessions = set()
    httpd.hosts = frozenset((*LOOPBACK, *(h.lower() for h in extra_hosts)))
    return httpd
