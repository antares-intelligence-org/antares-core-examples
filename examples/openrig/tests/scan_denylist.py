#!/usr/bin/env python3
"""Scan the whole examples tree, including scripts, against an external denylist.

ANTARES_EXAMPLES_DENYLIST names a UTF-8 file with one literal, case-sensitive
pattern per line. Blank lines and lines starting with # are ignored. Keep that
file outside the examples tree. When the variable is unset, the scan is skipped.
Reports only the file and line of each match, never the matched pattern.
Exit codes: 0 no matches or skipped, 1 matches found, 2 scan could not run.
"""
import os, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
SKIP_DIRS = {'.run', 'node_modules', '__pycache__', '.git'}


def main():
    path = os.environ.get('ANTARES_EXAMPLES_DENYLIST')
    if path is None:
        print("skip: denylist scan not run (ANTARES_EXAMPLES_DENYLIST is unset)")
        return 0
    if not path:
        print("error: ANTARES_EXAMPLES_DENYLIST is set but empty", file=sys.stderr)
        return 2
    deny = pathlib.Path(path).resolve()
    try:
        if deny.is_relative_to(ROOT):
            print("error: the denylist file must be outside the examples tree", file=sys.stderr)
            return 2
        lines = deny.read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeError) as exc:
        print(f"error: cannot read the denylist file: {exc.__class__.__name__}", file=sys.stderr)
        return 2
    patterns = [l for l in lines if l.strip() and not l.lstrip().startswith('#')]
    if not patterns:
        print("error: the denylist file contains no patterns", file=sys.stderr)
        return 2
    encoded = [p.encode('utf-8') for p in patterns]
    hits = files = 0
    for directory, dirs, names in os.walk(ROOT):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(names):
            f = pathlib.Path(directory) / name
            rel = f.relative_to(ROOT)
            try:
                data = os.readlink(f).encode() if f.is_symlink() else f.read_bytes()
            except OSError as exc:
                print(f"error: cannot read {rel}: {exc.__class__.__name__}", file=sys.stderr)
                return 2
            files += 1
            for n, line in enumerate(data.splitlines(), 1):
                if any(p in line for p in encoded):
                    print(f"denylisted content: {rel}:{n}")
                    hits += 1
            if any(p in name.encode() for p in encoded):
                print(f"denylisted content in a file name under {rel.parent}")
                hits += 1
    print(f"denylist scan: {files} file(s), {len(patterns)} pattern(s), {hits} hit(s)")
    return 1 if hits else 0


if __name__ == '__main__':
    sys.exit(main())
