#!/usr/bin/env python3
"""Separate network scope for pilot clients of the admission boundary.

Raw Core and the admission proxy stay in the host network namespace. A client
started through this launcher runs inside a bubblewrap sandbox with its own
network namespace (only its own loopback), a read-only view of the host root,
and exactly one writable bind: a directory holding the admission proxy's Unix
socket. Inside the scope a small loopback bridge listens on 127.0.0.1:<port> and
forwards to that Unix socket, so existing http://127.0.0.1 clients work unchanged.

From inside the scope, host loopback (where raw Core listens) is a different
network namespace and is unreachable, and the read-only root prevents writing
Core's SQLite file. The launcher verifies both before running the command and
fails closed if bubblewrap or user namespaces are unavailable, or if raw Core is
reachable from inside the scope.

Usage:
  agent_scope.py --socket /path/admission.sock --listen-port 11027 \
      --forbid-port 11026 [--forbid-path /path/core.db] -- <command> [args...]
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket_directory
import socket
import stat
import subprocess
import sys
import threading
from pathlib import Path

BRIDGE_ENV = "PILOT_SCOPE_BRIDGE"


def _pump(src: socket.socket, dst: socket.socket) -> None:
    try:
        while True:
            chunk = src.recv(65536)
            if not chunk:
                break
            dst.sendall(chunk)
    except OSError:
        pass
    finally:
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def run_bridge(listen_port: int, socket_path: str, command: list[str]) -> int:
    start_bridge(listen_port, socket_path)
    if not command:
        threading.Event().wait()
        return 0
    return subprocess.run(command).returncode


def _can_connect(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def start_bridge(listen_port: int, socket_path: str) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", listen_port))
    srv.listen(64)

    def accept_loop() -> None:
        while True:
            try:
                client, _ = srv.accept()
            except OSError:
                return
            upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                upstream.connect(socket_path)
            except OSError:
                client.close()
                upstream.close()
                continue
            client.settimeout(60)
            upstream.settimeout(60)
            threading.Thread(target=_pump, args=(client, upstream), daemon=True).start()
            threading.Thread(target=_pump, args=(upstream, client), daemon=True).start()

    threading.Thread(target=accept_loop, daemon=True).start()


def _can_connect_unix(socket_path: str) -> bool:
    try:
        st = os.stat(socket_path)
    except OSError:
        return False
    if not stat.S_ISSOCK(st.st_mode):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(socket_path)
            return True
    except OSError:
        return False


def scope_probe(listen_port: int, forbid_ports: list[int], forbid_paths: list[str]) -> int:
    sock_path = os.environ["PILOT_SCOPE_SOCKET"]
    unix_ok = _can_connect_unix(sock_path)
    start_bridge(listen_port, sock_path)
    report = {
        "scope": "agent",
        "bridgeReachable": unix_ok and _can_connect("127.0.0.1", listen_port),
    }
    reachable = [p for p in forbid_ports if _can_connect("127.0.0.1", p)]
    report["forbiddenPortsReachable"] = reachable
    writable = []
    for path in forbid_paths:
        try:
            fd = os.open(path, os.O_WRONLY)
            os.close(fd)
            writable.append(path)
        except OSError:
            pass
    report["forbiddenPathsWritable"] = writable
    import json
    print(json.dumps(report, sort_keys=True))
    return 0 if report["bridgeReachable"] and not reachable and not writable else 3


def main() -> int:
    if os.environ.get(BRIDGE_ENV) == "1":
        return run_bridge(int(os.environ["PILOT_SCOPE_LISTEN_PORT"]), os.environ["PILOT_SCOPE_SOCKET"], sys.argv[1:])

    parser = argparse.ArgumentParser(description="Run a command in the isolated agent network scope")
    parser.add_argument("--socket", required=True)
    parser.add_argument("--listen-port", type=int, required=True)
    parser.add_argument("--forbid-port", type=int, action="append", default=[])
    parser.add_argument("--forbid-path", action="append", default=[])
    parser.add_argument("--probe", action="store_true", help="print reachability report instead of running a command")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()

    bwrap = shutil.which("bwrap")
    if not bwrap:
        print("agent_scope: bubblewrap (bwrap) unavailable; refusing to run without network isolation", file=sys.stderr)
        return 4
    given = Path(args.socket)
    try:
        socket_directory.check_socket_directory(given, expect="socket", create=False)
    except socket_directory.SocketDirectoryError as exc:
        print(f"agent_scope: {exc}", file=sys.stderr)
        return 4
    sock = given.parent.resolve() / given.name
    if not sock.exists():
        print(f"agent_scope: admission socket not found at {sock}", file=sys.stderr)
        return 4
    sock_dir = str(sock.parent)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command

    inner = [sys.executable, str(Path(__file__).resolve())]
    inner_probe = [
        sys.executable, str(Path(__file__).resolve()), "--probe-inner",
        str(args.listen_port), ",".join(str(p) for p in args.forbid_port), ",".join(args.forbid_path),
    ]

    # --tmpfs /tmp hides host /tmp inside the sandbox. Re-expose read-only only the
    # specific paths the scope itself needs when they live under /tmp: this script,
    # and the caller's working directory (child commands may use paths relative to it).
    # Host /tmp itself is never re-bound, so other /tmp files and sockets stay hidden.
    script_path = Path(__file__).resolve()
    cwd = Path(os.getcwd()).resolve()
    tmp_root = Path("/tmp")

    def under_tmp(path: Path) -> bool:
        return path != tmp_root and tmp_root in path.parents

    reexpose: list[str] = []
    if under_tmp(script_path):
        reexpose += ["--ro-bind", str(script_path), str(script_path)]
        # The inner interpreter imports the sibling module. Bind only that file,
        # not its directory, so other files beside a /tmp launcher stay hidden.
        sibling = script_path.parent / "socket_directory.py"
        if sibling.is_file():
            reexpose += ["--ro-bind", str(sibling), str(sibling)]
    chdir_target = str(cwd)
    if cwd == tmp_root:
        chdir_target = "/"
    elif under_tmp(cwd):
        reexpose += ["--ro-bind", str(cwd), str(cwd)]

    bwrap_args = [
        bwrap, "--unshare-net", "--unshare-ipc", "--unshare-pid", "--die-with-parent", "--new-session",
        "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
        *reexpose,
        "--bind", sock_dir, sock_dir,
        "--chdir", chdir_target,
    ]
    env = {
        BRIDGE_ENV: "1",
        "PILOT_SCOPE_LISTEN_PORT": str(args.listen_port),
        "PILOT_SCOPE_SOCKET": str(sock),
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": "/tmp",
        "LANG": "C.UTF-8",
    }
    for name in ("PILOT_CORE_URL", "PILOT_TOP_DIR", "PILOT_PYTHON", "PILOT_RIG_BIN", "PILOT_CURSOR_FILE",
                 "PILOT_TELEMETRY_LOCK", "PILOT_SYNC_LOCK", "PILOT_RELAY_LOCK", "PILOT_SOURCE_INSTANCE",
                 "PILOT_FIXTURE_QITEMS", "PILOT_OPENRIG_BIN", "PILOT_RIG_HOME", "PILOT_OPENRIG_PORT", "PILOT_SEAT"):
        if name in os.environ:
            env[name] = os.environ[name]

    probe = subprocess.run(bwrap_args + inner_probe, env=env, text=True, capture_output=True, timeout=60)
    if probe.returncode != 0:
        print("agent_scope: isolation probe failed; refusing to run", file=sys.stderr)
        print(probe.stdout, probe.stderr, file=sys.stderr)
        return 3
    if args.probe:
        sys.stdout.write(probe.stdout)
        return 0
    if not command:
        print("agent_scope: no command given", file=sys.stderr)
        return 2
    return subprocess.run(bwrap_args + inner + command, env=env).returncode


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--probe-inner":
        ports = [int(p) for p in sys.argv[3].split(",") if p]
        paths = [p for p in sys.argv[4].split(",") if p]
        raise SystemExit(scope_probe(int(sys.argv[2]), ports, paths))
    raise SystemExit(main())
