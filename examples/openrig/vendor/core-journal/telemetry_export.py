#!/usr/bin/env python3
"""Finite OpenRig metadata export; explicit boot gaps and controlled retained recovery.
Only this isolated known store may use --recover-known-restart, never a silent cursor reset.
"""
import fcntl, json, os, pathlib, subprocess, sys, urllib.parse
import mirror

P = pathlib.Path(__file__).resolve().parent
FIELDS = {
    'events': ('seq', 'rigId', 'nodeId', 'type', 'originalTimestamp', 'createdAt'),
    'transitions': ('transitionId', 'qitemId', 'originalTimestamp', 'state', 'actorSession', 'identityProvenance', 'closureReason', 'closureTarget', 'createdAt'),
}


def get_cursor_file():
    override = os.environ.get('PILOT_CURSOR_FILE')
    return pathlib.Path(override) if override else (P / 'telemetry-cursors.json')


def get_lock_file():
    override = os.environ.get('PILOT_TELEMETRY_LOCK')
    return pathlib.Path(override) if override else (P / 'telemetry.lock')


def prop(v):
    return {'type': 'Property', 'value': v}


def put(e):
    base = mirror.resolve_base()
    code, raw = mirror.call('POST', base, e)
    if code not in (201, 409):
        raise RuntimeError(f'write failed: {code} {raw[:100]}')
    actual, raw = mirror.call('GET', base + '/' + urllib.parse.quote(e['id'], safe=''))
    if actual != 200:
        raise RuntimeError(f'readback GET failed: {actual}')
    got, _ = mirror.strict_json_loads(raw)
    for k, v in e.items():
        if k in ('id', 'type'):
            if got[k] != v:
                raise RuntimeError(f'conflict: {e["id"]} {k}')
        else:
            if got[k]['value'] != v['value']:
                raise RuntimeError(f'conflict: {e["id"]} {k}')
    return code == 201


def save(cp, cfg):
    cfg.parent.mkdir(parents=True, exist_ok=True)
    tmp = cfg.with_suffix('.tmp')
    tmp.write_text(json.dumps(cp, sort_keys=True))
    os.replace(tmp, cfg)


def rowkey(src, stream, m):
    return (src['hostId'], stream, m['seq' if stream == 'events' else 'transitionId'])


def existing():
    rows = mirror.fetch_all_entities('OpenRigTelemetryV2', options=None)
    index = {}
    for e in rows:
        t = e['sourceMetadata']['value']
        env, tokens = mirror.strict_json_loads(t)
        if mirror.digest(env) != e['receiptDigest']['value']:
            raise RuntimeError(f'tampered receiptDigest on {e["id"]}')
        mirror.check_telemetry_identity(env, tokens=tokens)
        # A retained row whose id is not its producer digest must not stand in for the real receipt.
        mirror.producer_node_key(e['id'], 'OpenRigTelemetryV2', mirror.telemetry_producer_key(env))
        key = rowkey(env['source'], env['stream'], env['metadata'])
        if key in index:
            raise RuntimeError('ambiguous retained receipt')
        index[key] = env['metadata']
    return index


def main():
    cfg = get_cursor_file()
    lock_file = get_lock_file()
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    rig_bin = str(mirror.get_rig_bin())
    with open(lock_file, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cp = mirror.strict_json_loads(cfg.read_text())[0] if cfg.exists() else {}
        idx = existing()
        for stream, fields in FIELDS.items():
            created = unchanged = covered = gap_receipts = 0
            recovery = False
            for _ in range(30):
                args = [rig_bin, 'telemetry', stream, '--limit', '128', '--json']
                cursor = cp.get(stream)
                args += ['--cursor', cursor] if cursor else ['--start', 'retained']
                page, page_tokens = mirror.strict_json_loads(subprocess.check_output(args, text=True, timeout=30))
                if page['schemaVersion'] != 1 or page['stream'] != ('queue-transitions' if stream == 'transitions' else stream):
                    raise RuntimeError('unexpected telemetry schema or stream')
                src = {k: page['source'].get(k) for k in ('hostId', 'bootEpoch', 'sequenceSpaceId')}
                # Validate the source identity before any receipt, coverage row or checkpoint is written.
                mirror.check_telemetry_identity({'source': src, 'stream': stream, 'metadata': {}}, require_key=False, tokens=page_tokens)
                # Validate the whole coverage body against the consumer contract before any write of this page.
                mirror.check_coverage_shape(page['coverage'])
                mirror.check_gap_count_token(page_tokens)
                pg = page['page']
                cov = page['coverage']
                if cov['eventPayloads'] != 'not_read':
                    raise RuntimeError('payloads must not be read')
                # Do not silently jump to a fresh high watermark or erase a failed checkpoint.
                receipt = {
                    'source': src,
                    'stream': stream,
                    'requestedAfter': pg['requestedAfter'],
                    'through': pg['through'],
                    'lastScanned': pg['lastScanned'],
                    'coverage': cov,
                    'returned': pg['returned'],
                    'scanned': pg['scanned'],
                    'withheld': pg['withheld'],
                    'filtered': pg['filtered'],
                }
                if cov['status'] == 'unavailable':
                    if page['rows']:
                        raise RuntimeError('unavailable coverage returned unexpected rows')
                    digest_val = mirror.digest(receipt)
                    gap_entity = {
                        'id': 'urn:ngsi-ld:OpenRigCoverage:' + digest_val,
                        'type': 'OpenRigCoverage',
                        'coverageReceipt': prop(mirror.canonical(receipt)),
                        'receiptDigest': prop(digest_val),
                    }
                    mirror.validate_serialized_entity(gap_entity, 'coverageReceipt')
                    put(gap_entity)
                    gap_receipts += 1
                    # Decide recovery before reporting, so cursorPreserved states what this run did.
                    controlled_reset = '--recover-known-restart' in sys.argv and not recovery
                    print(json.dumps({
                        'stream': stream,
                        'gap': cov,
                        'gapReceipt': digest_val,
                        'cursorPreserved': not controlled_reset,
                        'cursorReset': controlled_reset,
                    }))
                    if not controlled_reset:
                        raise RuntimeError('history unavailable; verified gap, checkpoint retained; controlled recovery required')
                    recovery = True
                    cp[stream] = None
                    save(cp, cfg)
                    continue
                # Validate every row of the page before the first write of the page, so one invalid
                # row never leaves earlier rows of the same page in the create-only store.
                prepared = []
                for row_index, row in enumerate(page['rows']):
                    mirror.check_identity_tokens(page_tokens, (('seq',), ('transitionId',)), ('rows', row_index))
                    norm = {k: row.get(k) for k in fields}
                    key = rowkey(src, stream, norm)
                    if key[-1] is None or key[-1] == '' or isinstance(key[-1], bool) or not norm['createdAt']:
                        raise RuntimeError('missing sequence key or createdAt')
                    envelope = {'source': src, 'stream': stream, 'metadata': norm}
                    mirror.check_telemetry_identity(envelope)
                    kind = norm.get('type') or norm.get('state')
                    if not isinstance(kind, str) or not kind:
                        raise RuntimeError(f'telemetry row event kind (type or state) is not a non-empty string: {kind!r}')
                    if not mirror.source_timestamp_ok(norm['createdAt']):
                        raise RuntimeError(f'telemetry row createdAt is not a valid RFC 3339 UTC timestamp: {norm["createdAt"]!r}')
                    prepared.append((norm, key, envelope, kind))
                # Serialize and validate the whole normalized page, including coverage and the next
                # checkpoint, before the first Core write. The write loop below only sends these entities.
                pending = []
                staged = dict(idx)
                for norm, key, envelope, kind in prepared:
                    serialized = mirror.canonical(envelope)
                    mirror.strict_json_loads(serialized)
                    serialized.encode('utf-8')
                    if key in staged:
                        if staged[key] != norm:
                            raise RuntimeError('sequence reused with changed metadata; halt, never infer store continuity')
                        pending.append((None, key, norm))
                        continue
                    eid = mirror.digest({'source': src, 'stream': stream, 'key': key[-1]})
                    e = {
                        'id': 'urn:ngsi-ld:OpenRigTelemetryV2:' + eid,
                        'type': 'OpenRigTelemetryV2',
                        'sourceMetadata': prop(serialized),
                        'receiptDigest': prop(mirror.digest(envelope)),
                        'eventKind': prop(kind),
                        'streamName': prop(stream),
                    }
                    e['sourceMetadata']['observedAt'] = norm['createdAt']
                    mirror.validate_serialized_entity(e, 'sourceMetadata')
                    pending.append((e, key, norm))
                    staged[key] = norm
                coverage_text = mirror.canonical(receipt)
                mirror.strict_json_loads(coverage_text)
                coverage_text.encode('utf-8')
                coverage_entity = None
                if pg['scanned'] or cov['gapCount']:
                    digest_val = mirror.digest(receipt)
                    coverage_entity = {
                        'id': 'urn:ngsi-ld:OpenRigCoverage:' + digest_val,
                        'type': 'OpenRigCoverage',
                        'coverageReceipt': prop(coverage_text),
                        'receiptDigest': prop(digest_val),
                    }
                    mirror.validate_serialized_entity(coverage_entity, 'coverageReceipt')
                if not (pg['nextCursor'] or not pg['hasMore']):
                    raise RuntimeError('missing nextCursor while hasMore is true')
                json.dumps({**cp, stream: pg['nextCursor']}, sort_keys=True, allow_nan=False).encode('utf-8')

                for e, key, norm in pending:
                    if e is None:
                        unchanged += 1
                        continue
                    if put(e):
                        created += 1
                    else:
                        unchanged += 1
                    idx[key] = norm
                if coverage_entity is not None:
                    put(coverage_entity)
                    covered += 1
                cp[stream] = pg['nextCursor']
                save(cp, cfg)
                if not pg['hasMore']:
                    break
            else:
                raise RuntimeError('bounded page limit; checkpoint saved')
            print(json.dumps({
                'stream': stream,
                'created': created,
                'unchanged': unchanged,
                'coverageReceipts': covered,
                'gapReceipts': gap_receipts,
                'historyCompleteness': cov['historyCompleteness'],
                'payloads': cov['eventPayloads'],
                'recovery': recovery,
            }))


if __name__ == '__main__':
    main()
