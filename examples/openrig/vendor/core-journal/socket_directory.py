"""Dedicated directory rule for the admission Unix socket.

The admission socket must live in a directory that exists only to hold that
socket. The directory must be a real directory, not a symlink, owned by the
caller, and mode 0700. Before the proxy binds, the directory must be empty.
At launch, it must contain only the admission socket.

Shared locations such as /tmp, /run, /, and the caller's home directory are
refused even if their mode were tightened, because binding their parent into
the sandbox would expose unrelated files and sockets.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path


class SocketDirectoryError(ValueError):
    """The admission socket is not in a dedicated directory."""


def _shared_roots() -> set[Path]:
    roots = {Path("/"), Path("/tmp"), Path("/run"), Path("/var/tmp")}
    home = os.environ.get("HOME")
    if home:
        roots.add(Path(home))
    try:
        roots.add(Path.home())
    except RuntimeError:
        pass
    resolved = set()
    for root in roots:
        try:
            resolved.add(root.resolve())
        except OSError:
            resolved.add(root)
    return resolved


def check_socket_parent(socket_path: str | os.PathLike[str], *, create: bool = False) -> Path:
    """Validate the parent directory without inspecting or changing its contents."""
    path = Path(socket_path)
    parent = path.parent
    if parent.is_symlink():
        raise SocketDirectoryError(f"admission socket directory is a symlink: {parent}")
    if not parent.exists():
        if not create:
            raise SocketDirectoryError(f"admission socket directory does not exist: {parent}")
        parent.mkdir(mode=0o700)
        os.chmod(parent, 0o700)
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise SocketDirectoryError(f"admission socket parent is not a directory: {parent}")
    resolved = parent.resolve()
    if resolved in _shared_roots():
        raise SocketDirectoryError(f"admission socket directory is a shared location: {resolved}")
    if info.st_uid != os.geteuid():
        raise SocketDirectoryError(f"admission socket directory is not owned by the caller: {parent}")
    if stat.S_IMODE(info.st_mode) != 0o700:
        raise SocketDirectoryError(
            f"admission socket directory mode is {oct(stat.S_IMODE(info.st_mode))}, expected 0o700: {parent}"
        )
    return parent


def check_socket_directory(socket_path: str | os.PathLike[str], *, expect: str, create: bool = False) -> Path:
    """Return the socket directory, or raise SocketDirectoryError.

    expect is "empty" before bind, or "socket" at launch.
    create makes a missing directory with mode 0700.
    """
    if expect not in ("empty", "socket"):
        raise ValueError(f"unknown socket directory expectation {expect!r}")
    path = Path(socket_path)
    parent = check_socket_parent(socket_path, create=create)
    names = sorted(os.listdir(parent))
    if expect == "empty":
        if names:
            raise SocketDirectoryError(f"admission socket directory is not empty before bind: {parent}")
    else:
        if names != [path.name]:
            raise SocketDirectoryError(f"admission socket directory must contain only the socket: {parent}")
        target = parent / path.name
        if not stat.S_ISSOCK(target.lstat().st_mode):
            raise SocketDirectoryError(f"admission socket path is not a socket: {target}")
    return parent
