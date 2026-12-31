"""Read-only Studio integration contract: source/recorded clocks and evidence references.
No writes and no OpenRig DB access. Synthetic isolated instance; not a production API.

Structured exit codes for sync_pilot.py classification:
- 0: all retained telemetry receipts verified against projected TOP evidence
- 2: transport, Core 5xx/unavailable, or invalid CLI arguments (fail closed; do not reproject)
- 3: projected TelemetryEvidence entity missing (HTTP 404; recoverable via create-only reprojection)
- 4: integrity, digest, linkage, or corrupt payload error (fail closed; do not reproject)
"""
import argparse, collections, datetime, hashlib, json, re, sys, urllib.parse
import mirror

TOP = 'https://top.scientix.ai/v1#'
EX = 'https://example.org/openrig-pilot#'
EXIT_TRANSPORT_ERROR = 2
EXIT_PROJECTION_MISSING = 3
EXIT_INTEGRITY_ERROR = 4
RFC3339_UTC_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?Z$')


def coverage_gap_total(covs):
    """Exact aggregate gap count, bounded to the JavaScript safe-integer range shared with Node."""
    total = sum(c['coverage']['gapCount'] for c in covs)
    if total > mirror.JS_SAFE_INT:
        _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'coverageGaps aggregate {total} exceeds the safe integer range')
    return total


def parse_utc_timestamp(value):
    """Exact integer nanoseconds since the epoch, matching Node parseStrictUtcIso (years 0001..9999)."""
    return mirror.utc_timestamp_nanos(value)



def _exit_error(code, kind, detail):
    print(json.dumps({'ok': False, 'errorClass': kind, 'detail': detail}), file=sys.stderr)
    raise SystemExit(code)


def read_entity(url, missing_is_projection=False):
    try:
        code, raw = mirror.call('GET', url)
    except mirror.CoreTransportError as exc:
        _exit_error(EXIT_TRANSPORT_ERROR, 'transport_error', str(exc))
    if code == 404 and missing_is_projection:
        _exit_error(EXIT_PROJECTION_MISSING, 'projection_missing', f'Projected evidence not found: {url}')
    if code != 200:
        _exit_error(EXIT_TRANSPORT_ERROR, 'transport_error', f'Core GET returned HTTP {code} for {url}')
    try:
        value, _ = mirror.strict_json_loads(raw)
        return value
    except (ValueError, mirror.StrictJsonError) as exc:
        _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'Corrupt JSON from Core for {url}: {exc}')


def by_type(entity_type):
    try:
        return mirror.fetch_all_entities(entity_type, options='sysAttrs')
    except mirror.CoreTransportError as exc:
        _exit_error(EXIT_TRANSPORT_ERROR, 'transport_error', str(exc))
    except Exception as exc:
        _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', str(exc))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--observed-through')
    p.add_argument('--recorded-through')
    p.add_argument('--summary', action='store_true')
    a = p.parse_args()

    obs_cutoff = None
    rec_cutoff = None
    try:
        if a.observed_through is not None:
            obs_cutoff = parse_utc_timestamp(a.observed_through)
        if a.recorded_through is not None:
            rec_cutoff = parse_utc_timestamp(a.recorded_through)
    except ValueError as exc:
        _exit_error(EXIT_TRANSPORT_ERROR, 'invalid_cutoff', str(exc))

    base = mirror.resolve_base()
    all_rows = by_type('OpenRigTelemetryV2')
    coverage = by_type('OpenRigCoverage')
    items = []
    seen_keys = set()

    for row in all_rows:
        try:
            text = row['sourceMetadata']['value']
            if not isinstance(text, str):
                raise TypeError('sourceMetadata.value must be a string')
            data, tokens = mirror.strict_json_loads(text)
            mirror.check_identity_tokens(tokens, mirror.TELEMETRY_IDENTITY_PATHS)
            if not isinstance(data, dict):
                raise TypeError('sourceMetadata JSON must be an object')
            stream = data['stream']
            if not isinstance(stream, str) or not stream:
                raise ValueError('stream must be a non-empty string')
            m = data['metadata']
            if not isinstance(m, dict):
                raise TypeError('metadata must be an object')
            expected_kind = m.get('type') or m.get('state')
            if not isinstance(expected_kind, str) or not expected_kind:
                raise ValueError('metadata must include a non-empty type or state')
            event_kind = row['eventKind']['value']
            if not isinstance(event_kind, str) or event_kind != expected_kind:
                raise ValueError(f'eventKind mismatch: attribute={event_kind!r}, covered={expected_kind!r}')
            if 'streamName' in row:
                stream_attr = row['streamName']['value']
                if not isinstance(stream_attr, str) or stream_attr != stream:
                    raise ValueError(f'streamName mismatch: attribute={stream_attr!r}, covered={stream!r}')
            obs = m['createdAt']
            recorded = row['createdAt']
            obs_dt = parse_utc_timestamp(obs)
            rec_dt = parse_utc_timestamp(recorded)
            digest_val = row['receiptDigest']['value']
            if not isinstance(digest_val, str) or not digest_val:
                raise ValueError('receiptDigest must be a non-empty string')
            # Verify the stored metadata against its digest before any cutoff filter, so a tampered
            # row cannot hide outside the cutoff window.
            if hashlib.sha256(text.encode()).hexdigest() != digest_val:
                raise ValueError('sourceMetadata does not match receiptDigest')
        except (KeyError, TypeError, ValueError, mirror.StrictJsonError) as exc:
            _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'Malformed telemetry row {row.get("id")}: {exc}')

        try:
            k = mirror.producer_node_key(row['id'], 'OpenRigTelemetryV2', mirror.telemetry_producer_key(data))
        except (RuntimeError, UnicodeEncodeError, ValueError) as exc:
            # A lone surrogate in a stored envelope cannot be UTF-8 encoded for hashing; fail closed
            # with the structured integrity error instead of an unhandled traceback.
            _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'{type(exc).__name__}: {exc}' if not isinstance(exc, RuntimeError) else str(exc))
        if k in seen_keys:
            _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'duplicate Core identity {row["id"]}')
        seen_keys.add(k)

        if obs_cutoff is not None and obs_dt > obs_cutoff:
            continue
        if rec_cutoff is not None and rec_dt > rec_cutoff:
            continue

        eid = 'urn:ngsi-ld:TelemetryEvidence:' + k
        oid = 'urn:ngsi-ld:TelemetryObservation:' + k
        ev = read_entity(base + '/' + urllib.parse.quote(eid, safe=''), missing_is_projection=True)
        try:
            valid = (
                hashlib.sha256(text.encode()).hexdigest() == digest_val == ev[TOP + 'integrityHash']['value']
                and ev[TOP + 'verifiesOutcome']['object'] == oid
                and ev[EX + 'sourceCoreEntity']['object'] == row['id']
            )
        except (KeyError, TypeError):
            valid = False
        if not valid:
            _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'Receipt linkage or digest mismatch for {k}')

        items.append({
            'eventId': row['id'],
            'eventKind': event_kind,
            'stream': stream,
            'observedAt': obs,
            'recordedAt': recorded,
            'sourceActorLabel': m.get('actorSession'),
            'actorIdentityStatus': 'source label only; not authenticated',
            'receiptDigest': digest_val,
            'receiptVerified': valid,
            'topEvidenceId': eid,
            'topObservationId': oid,
        })

    covs = []
    seen_coverage_ids = set()
    for c in coverage:
        try:
            raw_cov = c['coverageReceipt']['value']
            if not isinstance(raw_cov, str):
                raise TypeError('coverageReceipt.value must be a string')
            if hashlib.sha256(raw_cov.encode()).hexdigest() != c['receiptDigest']['value']:
                _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'Coverage digest mismatch for {c.get("id")}')
            # bind the coverage entity id to its receipt digest and refuse a repeated identity.
            coverage_id = c.get('id')
            if not isinstance(coverage_id, str) or coverage_id != 'urn:ngsi-ld:OpenRigCoverage:' + c['receiptDigest']['value']:
                raise ValueError('coverage identity does not match its receipt digest')
            if coverage_id in seen_coverage_ids:
                raise ValueError('duplicate coverage identity')
            seen_coverage_ids.add(coverage_id)
            parsed_cov, cov_tokens = mirror.strict_json_loads(raw_cov)
            # only the producer serialization counts, so a pretty-printed or otherwise
            # re-encoded copy of a stored receipt cannot be counted as a second coverage window.
            try:
                canonical_cov = mirror.canonical(parsed_cov)
                canonical_cov.encode('utf-8')
            except (ValueError, UnicodeEncodeError) as exc:
                raise ValueError(f'coverage receipt cannot be canonicalized: {exc}') from None
            if canonical_cov != raw_cov:
                raise ValueError('coverage receipt is not the producer canonical text')
            mirror.check_gap_count_token(cov_tokens)
            if not isinstance(parsed_cov, dict):
                raise TypeError('coverage receipt JSON must be an object')
            cov_body = parsed_cov['coverage']
            if not isinstance(cov_body, dict):
                raise TypeError('coverage field must be an object')
            gap_count = cov_body['gapCount']
            if isinstance(gap_count, bool) or not isinstance(gap_count, int) or gap_count < 0 or gap_count > mirror.JS_SAFE_INT:
                raise ValueError('coverage.gapCount must be a non-negative integer')
            gaps = cov_body['gaps']
            if not isinstance(gaps, list) or any(not isinstance(g, dict) or not isinstance(g.get('code'), str) for g in gaps):
                raise ValueError('coverage.gaps must be a list of objects with string code')
            covs.append(parsed_cov)
        except (KeyError, TypeError, ValueError, mirror.StrictJsonError) as exc:
            _exit_error(EXIT_INTEGRITY_ERROR, 'integrity_error', f'Malformed coverage row {c.get("id")}: {exc}')

    result = {
        'schema': 'openrig-antares-studio-evidence/v1',
        'source': 'retained metadata only',
        'fullHistory': 'unknown',
        'payloads': 'not_read',
        'observedThrough': a.observed_through,
        'recordedThrough': a.recorded_through,
        'eventCount': len(items),
        'verifiedReceipts': sum(1 for x in items if x['receiptVerified']),
        'coverageReceiptCount': len(covs),
        'byKind': dict(collections.Counter(x['eventKind'] for x in items)),
        'items': sorted(items, key=lambda x: (parse_utc_timestamp(x['observedAt']), x['eventId'])),
        'coverageGaps': coverage_gap_total(covs),
        'gapCodes': sorted({x['code'] for c in covs for x in c['coverage']['gaps']}),
    }
    if a.summary:
        result.pop('items')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
