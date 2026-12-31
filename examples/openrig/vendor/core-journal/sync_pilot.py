#!/usr/bin/env python3
"""Bounded synthetic pilot sync; no automatic cursor recovery or payload ingest.

Only genuinely missing/recoverable projection states (studio_evidence exit 3 or
verifiedReceipts < retained count) trigger create-only reprojection. Transport
errors (exit 2) and integrity/corrupt-payload errors (exit 4) fail closed.
"""
import argparse, datetime, fcntl, json, os, pathlib, subprocess, sys, time
import mirror

P = pathlib.Path(__file__).resolve().parent
EXIT_TRANSPORT_ERROR = 2
EXIT_PROJECTION_MISSING = 3
EXIT_INTEGRITY_ERROR = 4


class SyncFatalError(RuntimeError):
    """Non-recoverable sync failure (transport, HTTP 5xx, integrity, or corrupt payload)."""


class ProjectionMissingError(RuntimeError):
    """Recoverable missing-projection state eligible for create-only reprojection."""


def resolve_python():
    override = os.environ.get('PILOT_PYTHON')
    if override:
        return override
    venv_py = P / 'top-venv' / 'bin' / 'python'
    if venv_py.exists() and os.access(venv_py, os.X_OK):
        return str(venv_py)
    return sys.executable


def get_lock_path():
    override = os.environ.get('PILOT_SYNC_LOCK')
    return pathlib.Path(override) if override else (P / 'sync-pilot.lock')


def run(script, *args, classify_evidence=False):
    x = subprocess.run([resolve_python(), str(P / script), *args], text=True, capture_output=True, timeout=120)
    if x.returncode:
        if classify_evidence and x.returncode == EXIT_PROJECTION_MISSING:
            raise ProjectionMissingError(f'{script} reported missing projection (exit {x.returncode})')
        if classify_evidence and x.returncode == EXIT_INTEGRITY_ERROR:
            raise SyncFatalError(f'{script} failed integrity check (exit {x.returncode}): {x.stderr.strip()}')
        if classify_evidence and x.returncode == EXIT_TRANSPORT_ERROR:
            raise SyncFatalError(f'{script} failed transport/Core check (exit {x.returncode}): {x.stderr.strip()}')
        raise SyncFatalError(f'{script} failed (exit {x.returncode}); stop and inspect locally: {x.stderr.strip()}')
    return [mirror.strict_json_loads(line)[0] for line in x.stdout.splitlines() if line.startswith('{')]


def cycle():
    report = run('telemetry_export.py')
    try:
        rows = mirror.fetch_all_entities('OpenRigTelemetryV2', options=None)
    except Exception as exc:
        raise SyncFatalError(f'Core unavailable while counting retained telemetry: {exc}') from exc
    count = len(rows)

    try:
        summaries = run('studio_evidence.py', '--summary', classify_evidence=True)
        if not summaries:
            raise SyncFatalError('studio_evidence.py returned no JSON summary')
        summary = summaries[-1]
        if summary['verifiedReceipts'] < count:
            raise ProjectionMissingError(
                f'verifiedReceipts ({summary["verifiedReceipts"]}) < retained count ({count})'
            )
        if summary['verifiedReceipts'] > count:
            raise SyncFatalError(
                f'verifiedReceipts ({summary["verifiedReceipts"]}) exceeded retained count ({count})'
            )
        projected = False
    except ProjectionMissingError:
        run('top_telemetry_project.py')
        store_out = run('top_store.py', 'telemetry-projection.ttl')
        if not store_out or not store_out[-1].get('readbackShaclConforms'):
            raise SyncFatalError('SHACL verification failed after reprojection')
        summaries = run('studio_evidence.py', '--summary', classify_evidence=True)
        if not summaries:
            raise SyncFatalError('studio_evidence.py returned no JSON summary after reprojection')
        summary = summaries[-1]
        if summary['verifiedReceipts'] != count:
            raise SyncFatalError(f'readback incomplete: {summary["verifiedReceipts"]} != {count}')
        projected = True

    record = {
        'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'events': count,
        'verified': summary['verifiedReceipts'],
        'coverage': summary['coverageReceiptCount'],
        'knownGapOccurrences': summary['coverageGaps'],
        'projected': projected,
        'createdThisCycle': sum(x.get('created', 0) for x in report),
        'fullHistory': 'unknown',
    }
    print(json.dumps(record), flush=True)
    return record


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--cycles', type=int, default=1)
    p.add_argument('--seconds', type=int, default=20)
    a = p.parse_args()
    if not (1 <= a.cycles <= 60 and 10 <= a.seconds <= 300):
        raise SystemExit('bounded pilot only (cycles 1..60, seconds 10..300)')
    lock_path = get_lock_path()
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('sync-pilot lock already held by another writer')
        for n in range(a.cycles):
            cycle()
            if n + 1 < a.cycles:
                time.sleep(a.seconds)


if __name__ == '__main__':
    main()
