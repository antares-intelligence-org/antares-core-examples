#!/usr/bin/env python3
"""Create-only admission boundary for the OpenRig evidence pilot.

Antares Core v0.1.0 natively exposes PATCH and DELETE on /ngsi-ld/v1/entities/{id}.
Create-only enforcement is NOT a property of Core storage; it is enforced here:
- Permits GET and HEAD on /ngsi-ld/v1/entities and /ngsi-ld/v1/entities/{id}.
- Permits POST only on /ngsi-ld/v1/entities (exact entity create endpoint).
- Fails closed with HTTP 405 Method Not Allowed on PATCH, DELETE, PUT, and any
  entity mutation or batch upsert/update/delete paths.
- Rejects ambiguous request targets (absolute-form, //, dot segments, encoded
  separators or dot segments, backslashes, fragments) with HTTP 400 instead of
  forwarding an unnormalized path.
- Bounds request bodies (HTTP 413 above the limit), rejects Transfer-Encoding,
  and applies client and upstream timeouts.

Writer isolation from raw Core is NOT provided by this proxy alone: on a shared
loopback any local process can reach raw Core directly. Isolation requires the
separate network scope in agent_scope.py (raw Core reachable only through a Unix
socket owned by the proxy). Until that scope is verified on the staging host,
this boundary is proxy behavior, not enforceable writer isolation.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import http.server
import json
import os
import re
import socket
import stat
import sys
import socketserver
import socket_directory
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ALLOWED_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
CREATE_ENTITY_PATH = "/ngsi-ld/v1/entities"
MAX_BODY_BYTES = 1_048_576
CLIENT_TIMEOUT_SECONDS = 10
UPSTREAM_TIMEOUT_SECONDS = 10


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Disable both ambient HTTP(S)_PROXY env vars and 3xx redirects so the configured
# loopback upstream URL is the only network target this boundary can ever contact.
_UPSTREAM_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _NoRedirectHandler(),
)
MAX_TARGET_LENGTH = 4096
ENCODED_OCTET_RE = re.compile(r"%([0-9A-Fa-f]{2})")
ALLOWED_ENCODED_OCTETS = frozenset({"3a"})  # ':' inside NGSI-LD entity ids
SAFE_PATH_RE = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*$")
SAFE_QUERY_RE = re.compile(r"^[A-Za-z0-9._~!$&'()*+,;=:@%/?-]*$")


class AmbiguousTarget(ValueError):
    pass


def check_request_target(target: str) -> tuple[str, str, bool]:
    """Return (path, query) for a strictly origin-form, already normalized target."""
    if not target or len(target) > MAX_TARGET_LENGTH:
        raise AmbiguousTarget("empty or oversized request target")
    if not target.startswith("/") or target.startswith("//"):
        raise AmbiguousTarget("request target must be origin-form with a single leading slash")
    if "#" in target or "\\" in target or any(ord(c) <= 0x20 or ord(c) == 0x7F for c in target):
        raise AmbiguousTarget("request target contains a fragment, backslash, or control character")
    path, sep, query = target.partition("?")
    if "//" in path:
        raise AmbiguousTarget("request target contains an empty path segment")
    if "%" in path:
        octets = ENCODED_OCTET_RE.findall(path)
        if path.count("%") != len(octets) or any(o.lower() not in ALLOWED_ENCODED_OCTETS for o in octets):
            raise AmbiguousTarget("request target contains percent-encoding other than %3A")
    if not SAFE_PATH_RE.match(path) or (sep and not SAFE_QUERY_RE.match(query)):
        raise AmbiguousTarget("request target contains disallowed characters")
    for segment in path.split("/"):
        if segment in (".", ".."):
            raise AmbiguousTarget("request target contains a dot segment")
    return path, query, bool(sep)


def _validate_loopback(host: str, label: str) -> str:
    if host not in ALLOWED_LOOPBACK_HOSTS:
        raise ValueError(f"{label} must bind or target loopback only, got {host!r}")
    return host


def _validate_upstream_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "http":
        raise ValueError(f"upstream URL must use http on loopback, got {parsed.scheme!r}")
    _validate_loopback(parsed.hostname or "", "upstream host")
    return url.rstrip("/")


def _is_permitted_request(method: str, path_only: str) -> tuple[bool, int, str]:
    normalized = path_only.rstrip("/") or "/"
    if method in ("GET", "HEAD"):
        if normalized == CREATE_ENTITY_PATH or normalized.startswith(CREATE_ENTITY_PATH + "/"):
            return True, 200, "ok"
        return False, 404, "unknown_route"
    if method == "POST":
        if normalized == CREATE_ENTITY_PATH:
            return True, 200, "ok"
        return False, 405, "post_mutation_path_denied"
    return False, 405, "create_only_boundary"


class _UpstreamMixin:
    upstream_url: str


class AdmissionBoundaryServer(_UpstreamMixin, http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, bind_host: str, bind_port: int, upstream_url: str) -> None:
        _validate_loopback(bind_host, "bind host")
        self.upstream_url = _validate_upstream_url(upstream_url)
        super().__init__((bind_host, bind_port), AdmissionRequestHandler)



def _unix_socket_is_dead(socket_path: str) -> bool:
    """True only when a connection attempt fails with ECONNREFUSED."""
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(1)
    try:
        probe.connect(socket_path)
    except ConnectionRefusedError:
        return True
    except OSError as exc:
        if exc.errno == errno.ECONNREFUSED:
            return True
        return False
    else:
        return False
    finally:
        probe.close()


class UnixAdmissionBoundaryServer(_UpstreamMixin, socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """Admission boundary on a Unix domain socket, for use as the only route out of an agent scope."""

    daemon_threads = True

    def __init__(self, socket_path: str, upstream_url: str) -> None:
        self.upstream_url = _validate_upstream_url(upstream_url)
        # Validate the parent before deleting anything. A refused start must leave a live socket.
        parent = socket_directory.check_socket_parent(socket_path, create=True)
        lock_fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            self._remove_verified_dead_socket(socket_path, parent)
            socket_directory.check_socket_directory(socket_path, expect="empty", create=False)
            old_umask = os.umask(0o077)
            try:
                super().__init__(socket_path, AdmissionRequestHandler)
            finally:
                os.umask(old_umask)
            os.chmod(socket_path, 0o600)
        finally:
            os.close(lock_fd)

    def _remove_verified_dead_socket(self, socket_path: str, parent: Path) -> None:
        if not os.path.lexists(socket_path):
            return
        names = sorted(os.listdir(parent))
        if names != [Path(socket_path).name]:
            raise socket_directory.SocketDirectoryError(
                f"admission socket directory must contain only the socket before cleanup: {parent}"
            )
        info = os.lstat(socket_path)
        if not stat.S_ISSOCK(info.st_mode):
            raise socket_directory.SocketDirectoryError(f"admission socket path is not a socket: {socket_path}")
        if info.st_uid != os.geteuid():
            raise socket_directory.SocketDirectoryError(f"admission socket is not owned by the caller: {socket_path}")
        if not _unix_socket_is_dead(socket_path):
            raise socket_directory.SocketDirectoryError(
                f"admission socket is live or unverified and was left in place: {socket_path}"
            )
        os.unlink(socket_path)


class AdmissionRequestHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = CLIENT_TIMEOUT_SECONDS

    def log_message(self, format: str, *args: object) -> None:
        if not isinstance(self.client_address, tuple):
            sys.stderr.write("%s - %s\n" % (self.client_address or "unix", format % args))
            return
        super().log_message(format, *args)

    def _send_json(self, status: int, payload: dict, extra_headers: dict[str, str] | None = None, close: bool = False) -> None:
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _relay(self, status: int, headers, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", headers.get("Content-Type", "application/json"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def parse_request(self) -> bool:
        # Capture the raw request target: BaseHTTPRequestHandler rewrites a leading
        # "//" in self.path, which would hide an ambiguous absolute-form-like target.
        parts = self.raw_requestline.decode("iso-8859-1").split()
        self.raw_target = parts[1] if len(parts) >= 2 else ""
        return super().parse_request()

    def _handle(self) -> None:
        try:
            path, query, has_query = check_request_target(getattr(self, "raw_target", self.path))
        except AmbiguousTarget as exc:
            self._send_json(400, {"ok": False, "error": "ambiguous_request_target", "detail": str(exc)}, close=True)
            return

        permitted, err_status, err_code = _is_permitted_request(self.command, path)
        if not permitted:
            headers = {"Allow": "GET, HEAD, POST"} if err_status == 405 else None
            self._send_json(
                err_status,
                {
                    "ok": False,
                    "error": err_code,
                    "method": self.command,
                    "path": path,
                    "detail": "Admission boundary permits GET, HEAD, and create-only POST /ngsi-ld/v1/entities; Core storage is not natively immutable.",
                },
                extra_headers=headers,
                close=True,
            )
            return

        if self.headers.get("Transfer-Encoding") is not None:
            self._send_json(400, {"ok": False, "error": "transfer_encoding_not_accepted"}, close=True)
            return
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) > 1:
            self._send_json(400, {"ok": False, "error": "duplicate_content_length"}, close=True)
            return
        length = 0
        if lengths:
            raw_length = lengths[0].strip()
            if not re.fullmatch(r"[0-9]{1,19}", raw_length):
                self._send_json(400, {"ok": False, "error": "invalid_content_length"}, close=True)
                return
            length = int(raw_length)
        if length > MAX_BODY_BYTES:
            self._send_json(413, {"ok": False, "error": "request_body_too_large", "limit": MAX_BODY_BYTES}, close=True)
            return
        if self.command != "POST" and length:
            self._send_json(400, {"ok": False, "error": "body_not_accepted_for_method"}, close=True)
            return
        body = None
        if self.command == "POST":
            if has_query:
                self._send_json(400, {"ok": False, "error": "query_not_accepted_on_create", "detail": "create-only POST /ngsi-ld/v1/entities accepts no query string"}, close=True)
                return
            body = self.rfile.read(length) if length > 0 else b""

        target = f"{self.server.upstream_url}{path}" + (f"?{query}" if query else "")
        fwd_headers = {"Accept": self.headers.get("Accept", "application/json")}
        if body is not None:
            fwd_headers["Content-Type"] = self.headers.get("Content-Type", "application/json")
        req = urllib.request.Request(target, data=body, method=self.command, headers=fwd_headers)
        try:
            with _UPSTREAM_OPENER.open(req, timeout=UPSTREAM_TIMEOUT_SECONDS) as upstream:
                self._relay(upstream.status, upstream.headers, b"" if self.command == "HEAD" else upstream.read())
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400:
                self._send_json(502, {"ok": False, "error": "upstream_redirect_refused"}, close=True)
                return
            self._relay(exc.code, exc.headers, b"" if self.command == "HEAD" else exc.read())
        except Exception:
            self._send_json(502, {"ok": False, "error": "upstream_unavailable"}, close=True)

    do_GET = _handle
    do_HEAD = _handle
    do_POST = _handle
    do_PATCH = _handle
    do_DELETE = _handle
    do_PUT = _handle
    do_OPTIONS = _handle


def main() -> None:
    parser = argparse.ArgumentParser(description="Create-only admission boundary for Antares Core")
    parser.add_argument("--host", default=os.environ.get("PILOT_ADMISSION_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PILOT_ADMISSION_PORT", "11027")))
    parser.add_argument("--unix-socket", default=os.environ.get("PILOT_ADMISSION_SOCKET"))
    parser.add_argument("--upstream", default=os.environ.get("PILOT_CORE_UPSTREAM_URL", "http://127.0.0.1:11026"))
    args = parser.parse_args()
    if args.unix_socket:
        server = UnixAdmissionBoundaryServer(args.unix_socket, args.upstream)
    else:
        server = AdmissionBoundaryServer(args.host, args.port, args.upstream)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
