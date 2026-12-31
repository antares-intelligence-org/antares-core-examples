#!/usr/bin/env python3
"""Linux-only owned-process receipt and pidfd-based shutdown."""
import json
import os
from pathlib import Path
import select
import signal
import sys

def identity(pid):
    root = Path("/proc") / str(pid)
    stat = (root / "stat").read_text()
    # Field 2 can contain spaces or parentheses; fields after the last ')' start at 3.
    start_ticks = int(stat.rsplit(")", 1)[1].split()[19])
    uid = root.stat().st_uid
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    if uid != os.geteuid():
        raise ValueError("process is not owned by this user")
    return {"pid": pid, "startTicks": start_ticks, "uid": uid, "bootId": boot}

def record(path, pid):
    if pid <= 1:
        raise ValueError("invalid child PID")
    value = identity(pid)
    # No overwrite: a stale record must be resolved, not silently replaced.
    with path.open("x") as file:
        json.dump(value, file)
        file.write("\n")

def stop(path):
    if not path.exists():
        return
    value = json.loads(path.read_text())
    if not isinstance(value, dict) or set(value) != {"pid", "startTicks", "uid", "bootId"}:
        raise ValueError("invalid process identity receipt")
    pid = value["pid"]
    if type(pid) is not int or pid <= 1 or value["uid"] != os.geteuid():
        raise ValueError("invalid or foreign PID receipt")
    try:
        fd = os.pidfd_open(pid)
    except ProcessLookupError:
        path.unlink()
        return
    try:
        if identity(pid) != value:
            raise ValueError("stale PID identity; refusing signal")
        watcher = select.poll()
        watcher.register(fd, select.POLLIN)
        if not watcher.poll(0):
            signal.pidfd_send_signal(fd, signal.SIGTERM)
            if not watcher.poll(10000):
                signal.pidfd_send_signal(fd, signal.SIGKILL)
                if not watcher.poll(5000):
                    raise RuntimeError("owned process did not exit")
        path.unlink()
    finally:
        os.close(fd)

def main():
    if len(sys.argv) == 4 and sys.argv[1] == "record":
        record(Path(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "stop":
        stop(Path(sys.argv[2]))
    else:
        raise ValueError("usage: process_identity.py record PATH PID | stop PATH")

if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"process_identity: {exc}", file=sys.stderr)
        sys.exit(2)
