#!/usr/bin/env python3
"""Synthetic OpenRig queue-transition mirror to Antares Core via the create-only admission boundary.
Uses only supported CLI + broker API, no raw transcripts or DB reads.
Journal source remains authoritative. Create-only enforcement lives at the loopback
admission boundary (admission_proxy.py), not Core native storage.
"""
import datetime, argparse, hashlib, http.client, json, math, os, re, pathlib, subprocess, sys, urllib.error, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_BASE = 'http://127.0.0.1:11027/ngsi-ld/v1/entities'
DEFAULT_SOURCE_INSTANCE = 'openrig-isolated-pilot'
DEFAULT_PAGE_SIZE = 200
MAX_PAGES = 1000
BASE = os.environ.get('PILOT_CORE_URL', DEFAULT_BASE)
RIG = pathlib.Path(os.environ.get('PILOT_RIG_BIN', str(ROOT / 'rig-pilot')))
FIELDS = ('transitionId', 'qitemId', 'ts', 'state', 'actorSession', 'closureReason', 'closureTarget')


LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1'})


class CoreTransportError(RuntimeError):
    """Raised when the Core admission boundary or backing Core cannot be reached or returns HTTP 5xx."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# Disable ambient HTTP(S)_PROXY env vars and 3xx redirects so every pilot client
# talks directly to the configured loopback admission boundary and never elsewhere.
_CORE_OPENER = urllib.request.build_opener(
    urllib.request.ProxyHandler({}),
    _NoRedirectHandler(),
)


def _validate_core_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'http' or not parsed.hostname:
        raise ValueError(f'Core URL must use http:// on loopback, got {url!r}')
    if parsed.username is not None or parsed.password is not None:
        raise ValueError(f'Core URL must not embed credentials, got {url!r}')
    if parsed.hostname not in LOOPBACK_HOSTS:
        raise ValueError(f'Core URL must target loopback only, got {url!r}')
    return url.rstrip('/')


def resolve_base(override=None):
    raw = override if override else os.environ.get('PILOT_CORE_URL', BASE)
    return _validate_core_url(raw)


def get_rig_bin():
    override = os.environ.get('PILOT_RIG_BIN')
    return pathlib.Path(override) if override else RIG


def get_source_instance(override=None):
    if override:
        return override
    return os.environ.get('PILOT_SOURCE_INSTANCE', DEFAULT_SOURCE_INSTANCE)


CANONICAL_ID_HEX = re.compile(r'[0-9a-f]{64}')


def canonical_node_key(entity_id, entity_type):
    """Return the producer digest suffix of a canonical Core id, or fail closed.

    Producers (mirror.entity, telemetry_export.py) write ids as
    urn:ngsi-ld:<entity_type>:<64 lowercase hex>. The TOP node suffix is that digest.
    Deriving it from the final colon segment alone lets distinct ids that share that
    segment collapse onto one TOP node, so any other shape is rejected.
    """
    prefix = 'urn:ngsi-ld:' + entity_type + ':'
    if not isinstance(entity_id, str) or not entity_id.startswith(prefix):
        raise RuntimeError(f'non-canonical {entity_type} id: {entity_id!r}')
    suffix = entity_id[len(prefix):]
    if not CANONICAL_ID_HEX.fullmatch(suffix):
        raise RuntimeError(f'non-canonical {entity_type} id: {entity_id!r}')
    return suffix


TELEMETRY_STREAM_KEYS = {'events': 'seq', 'transitions': 'transitionId'}


# Commit 13 identity domain. An identity value is a non-empty string, or a non-bool integer
# within the JavaScript safe range -(2**53 - 1) .. 2**53 - 1. Floats (including 1.0), bools,
# unsafe integers, objects, arrays, empty strings, strings with an unpaired surrogate and null are rejected, except that
# source.sequenceSpaceId may be null because live OpenRig pages report it absent or null and
# the producer stores that null, and bootEpoch may be null when a page omits it. Every admitted value serializes identically under Python
# json.dumps and Node JSON.stringify.
JS_SAFE_INT = 2**53 - 1


def _has_unpaired_surrogate(value):
    return any(0xD800 <= ord(ch) <= 0xDFFF for ch in value)


def identity_value_ok(value, allow_null=False):
    if value is None:
        return allow_null
    if isinstance(value, str):
        # Only Unicode scalar values: an unpaired surrogate serializes differently in Python
        # json.dumps (raw surrogate, then a UTF-8 encode failure) and Node JSON.stringify
        # (escaped \ud800), so both surfaces reject it. Supplementary-plane characters are scalars.
        return value != '' and not _has_unpaired_surrogate(value)
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return -JS_SAFE_INT <= value <= JS_SAFE_INT
    return False


def require_identity_value(value, field, allow_null=False):
    if not identity_value_ok(value, allow_null):
        raise RuntimeError(f'identity field {field} is outside the admitted domain: {value!r}')
    return value


TELEMETRY_SOURCE_KEYS = ('hostId', 'bootEpoch', 'sequenceSpaceId')


def check_telemetry_identity(envelope, require_key=True, tokens=None, prefix=()):
    """Reject telemetry identity fields outside the admitted domain (source and sequence key)."""
    if tokens is not None:
        check_identity_tokens(tokens, TELEMETRY_IDENTITY_PATHS, prefix)
    if not isinstance(envelope, dict):
        raise RuntimeError('telemetry envelope is not an object')
    src = envelope.get('source')
    if not isinstance(src, dict):
        raise RuntimeError('telemetry envelope lacks source object')
    extra = sorted(set(src) - set(TELEMETRY_SOURCE_KEYS))
    if extra:
        raise RuntimeError(f'telemetry source has unknown identity keys {extra}')
    if 'hostId' not in src:
        raise RuntimeError('telemetry source lacks hostId')
    require_identity_value(src['hostId'], 'source.hostId')
    # bootEpoch and sequenceSpaceId may be absent or null: the producer stores an omitted field as null.
    for field in ('bootEpoch', 'sequenceSpaceId'):
        if field in src:
            require_identity_value(src[field], f'source.{field}', allow_null=True)
    stream = envelope.get('stream')
    meta = envelope.get('metadata')
    if not require_key:
        return
    if isinstance(stream, str) and stream in TELEMETRY_STREAM_KEYS and isinstance(meta, dict):
        name = TELEMETRY_STREAM_KEYS[stream]
        require_identity_value(meta.get(name), f'metadata.{name}')


def check_journal_identity(source, tokens=None, prefix=()):
    """Reject journal identity fields outside the admitted domain."""
    if tokens is not None:
        check_identity_tokens(tokens, tuple((f,) for f in JOURNAL_IDENTITY_FIELDS), prefix)
    if not isinstance(source, dict):
        raise RuntimeError('JournalEvent sourceEvent is not an object')
    for field in ('sourceInstance', 'transitionId', 'qitemId'):
        if field not in source:
            raise RuntimeError(f'JournalEvent sourceEvent lacks identity field {field!r}')
        require_identity_value(source[field], field)


RFC3339_UTC_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?Z$')


def source_timestamp_ok(value):
    """True when value is a non-empty RFC 3339 UTC timestamp ending in Z with a real calendar date."""
    if not isinstance(value, str):
        return False
    m = RFC3339_UTC_RE.fullmatch(value)
    if not m:
        return False
    try:
        datetime.datetime(*(int(m.group(i)) for i in range(1, 7)), tzinfo=datetime.timezone.utc)
    except ValueError:
        return False
    return True


def utc_timestamp_nanos(value):
    """Exact integer nanoseconds since the epoch for an RFC 3339 UTC timestamp, or raise ValueError.

    Shared instant ordering for the Studio readback and both TOP projectors, so mixed fractional
    precision (for example 00:00:00Z and 00:00:00.5Z) orders by instant, never lexicographically.
    """
    if not isinstance(value, str):
        raise ValueError(f'invalid RFC 3339 UTC timestamp (must end with Z): {value!r}')
    m = RFC3339_UTC_RE.fullmatch(value)
    if not m:
        raise ValueError(f'invalid RFC 3339 UTC timestamp (must end with Z): {value!r}')
    year, month, day, hour, minute, second = (int(m.group(i)) for i in range(1, 7))
    frac = m.group(7) or ''
    stamp = datetime.datetime(year, month, day, hour, minute, second, tzinfo=datetime.timezone.utc)
    delta = stamp - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000_000 + (int(frac.ljust(9, '0')) if frac else 0)


def journal_producer_key(source):
    """Recompute the producer identity suffix of a JournalEvent from its digest-covered sourceEvent.

    mirror.entity derives it as digest({sourceInstance, transitionId, qitemId}). A canonical-shaped
    id whose suffix is not this digest was not generated by the producer and fails closed.
    """
    check_journal_identity(source)
    try:
        return digest({k: source[k] for k in ('sourceInstance', 'transitionId', 'qitemId')})
    except KeyError as exc:
        raise RuntimeError(f'JournalEvent sourceEvent lacks identity field {exc}') from None


def telemetry_producer_key(envelope):
    """Recompute the producer identity suffix of an OpenRigTelemetryV2 row from its covered envelope.

    telemetry_export.py derives it as digest({source, stream, key}), where key is metadata.seq for
    the events stream and metadata.transitionId for the transitions stream.
    """
    if not isinstance(envelope, dict):
        raise RuntimeError('telemetry envelope is not an object')
    src = envelope.get('source')
    stream = envelope.get('stream')
    meta = envelope.get('metadata')
    check_telemetry_identity(envelope)
    if not isinstance(src, dict) or 'hostId' not in src:
        raise RuntimeError('telemetry envelope lacks source.hostId')
    if not isinstance(stream, str) or stream not in TELEMETRY_STREAM_KEYS:
        raise RuntimeError(f'telemetry envelope has unknown stream {stream!r}')
    if not isinstance(meta, dict):
        raise RuntimeError('telemetry envelope lacks metadata object')
    key = meta.get(TELEMETRY_STREAM_KEYS[stream])
    if key is None or key == '':
        raise RuntimeError('telemetry envelope lacks sequence key')
    return digest({'source': src, 'stream': stream, 'key': key})


def producer_node_key(entity_id, entity_type, expected_key):
    """Return the canonical node key only when it equals the recomputed producer key."""
    key = canonical_node_key(entity_id, entity_type)
    if key != expected_key:
        raise RuntimeError(f'{entity_type} id {entity_id} does not match its producer identity')
    return key


def canonical(data):
    text = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)
    # Python integers are unbounded; Node decodes every JSON number as a double.
    stack = [data]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            stack.extend(value.values())
        elif isinstance(value, (list, tuple)):
            stack.extend(value)
        elif isinstance(value, int) and not isinstance(value, bool):
            try:
                float(value)
            except OverflowError:
                raise ValueError('integer JSON number is outside the finite double range') from None
    return text


def validate_serialized_entity(e, receipt_field=None):
    """Serialize a complete Core entity as UTF-8 and recheck its receipt before any write."""
    if receipt_field is not None:
        strict_json_loads(e[receipt_field]['value'])
    serialized = canonical(e)
    encoded = serialized.encode('utf-8')
    strict_json_loads(serialized)
    return encoded


def digest(data):
    return hashlib.sha256(canonical(data).encode()).hexdigest()


def call(method, url, data=None, timeout=10):
    _validate_core_url(url)
    req = urllib.request.Request(
        url,
        method=method,
        headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
        data=None if data is None else canonical(data).encode(),
    )
    try:
        with _CORE_OPENER.open(req, timeout=timeout) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            raise CoreTransportError(f'Core redirect refused (HTTP {exc.code}) for {method} {url}') from exc
        try:
            return exc.code, exc.read()
        except (OSError, http.client.HTTPException) as body_exc:
            # An error response whose body is reset, times out, or is cut off is still a transport failure.
            # This read runs inside the HTTPError handler, so the outer except clause cannot catch it.
            raise CoreTransportError(f'Core transport error for {method} {url}: {body_exc}') from body_exc
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
        # a connection dropped mid-body raises IncompleteRead, which is a transport failure.
        raise CoreTransportError(f'Core transport error for {method} {url}: {exc}') from exc


class PaginationError(RuntimeError):
    """Raised when Core pagination cannot prove a complete, consistent result; callers fail closed."""


def fetch_all_entities(entity_type, base_url=None, options='sysAttrs', page_size=DEFAULT_PAGE_SIZE, max_pages=MAX_PAGES):
    """Paginate through all Core entities of entity_type using explicit limit and offset.

    Ends only on an empty page. Any nonempty page that repeats an already returned id,
    repeats an id within the page, carries a missing or non-string id, or returns more
    rows than requested fails closed with PaginationError instead of returning a partial
    result. Offset pagination is not a snapshot: concurrent inserts or deletes between
    pages can shift offsets, and a repeated id is treated as that failure, never as
    end-of-data.
    """
    if page_size < 1 or page_size > 1000:
        raise ValueError(f'page_size must be between 1 and 1000, got {page_size}')
    base = resolve_base(base_url)
    results = []
    seen = set()
    offset = 0
    for _ in range(max_pages):
        params = {'type': entity_type, 'limit': str(page_size), 'offset': str(offset)}
        if options:
            params['options'] = options
        url = base + '?' + urllib.parse.urlencode(params)
        status, raw = call('GET', url)
        if status != 200:
            raise CoreTransportError(f'Core GET {entity_type} failed with HTTP {status}: {raw[:200]!r}')
        try:
            page, tokens = strict_json_loads(raw)
        except StrictJsonError as exc:
            raise PaginationError(f'Core GET {entity_type} returned JSON outside the receipt domain: {exc}') from None
        if not isinstance(page, list):
            raise PaginationError(f'Core GET {entity_type} returned non-list payload')
        if not page:
            return results
        if len(page) > page_size:
            raise PaginationError(f'Core GET {entity_type} returned {len(page)} rows for limit {page_size}')
        for row_index, row in enumerate(page):
            row_id = row.get('id') if isinstance(row, dict) else None
            if not isinstance(row_id, str) or not row_id:
                raise PaginationError(f'Core GET {entity_type} returned a row without a string id')
            if row_id in seen:
                raise PaginationError(
                    f'Core pagination for {entity_type} repeated entity {row_id} at offset {offset}; '
                    'offset ignored or view changed; failing closed instead of returning a partial result'
                )
            seen.add(row_id)
            if entity_type == 'JournalEvent' and isinstance(row.get('sourceEvent'), dict) and isinstance(row['sourceEvent'].get('value'), dict):
                # Journal identity lives in an object attribute, so its raw tokens are only visible in the Core page text.
                check_identity_tokens(tokens, tuple((f,) for f in JOURNAL_IDENTITY_FIELDS), (row_index, 'sourceEvent', 'value'))
            results.append(row)
        offset += len(page)
    raise PaginationError(f'Core pagination exceeded max_pages={max_pages} for type={entity_type} without an empty page')


def prop(value, observed=None):
    p = {'type': 'Property', 'value': value}
    if observed:
        p['observedAt'] = observed
    return p


def entity(event, source_instance=None):
    source = {k: event[k] for k in FIELDS if k in event and event[k] is not None}
    source['sourceInstance'] = get_source_instance(source_instance)
    # Validate identity and source time before any write, so the create-only store is never poisoned.
    check_journal_identity(source)
    if not source_timestamp_ok(source.get('ts')):
        raise RuntimeError(f'journal transition ts is not a valid RFC 3339 UTC timestamp: {source.get("ts")!r}')
    event_id = digest({
        'sourceInstance': source['sourceInstance'],
        'transitionId': source['transitionId'],
        'qitemId': source['qitemId'],
    })
    return {
        'id': 'urn:ngsi-ld:JournalEvent:' + event_id,
        'type': 'JournalEvent',
        'sourceEvent': prop(source, source['ts']),
        'receiptDigest': prop(digest(source)),
        'eventState': prop(source['state']),
        'sourceQueueId': prop(source['qitemId']),
    }


def check(e, base_url=None):
    base = resolve_base(base_url)
    status, raw = call('GET', base + '/' + urllib.parse.quote(e['id'], safe=''))
    if status != 200:
        raise RuntimeError(f'GET failed {status}')
    obj, _ = strict_json_loads(raw)
    for field in ['sourceEvent', 'receiptDigest', 'eventState', 'sourceQueueId']:
        if obj.get(field, {}).get('value') != e[field]['value']:
            raise RuntimeError('receipt field mismatch ' + field)
    if obj['sourceEvent'].get('observedAt') != e['sourceEvent']['observedAt']:
        raise RuntimeError('source time mismatch')


def _resolve_qitems(cli_qitems):
    if cli_qitems:
        return cli_qitems
    env_qitems = os.environ.get('PILOT_FIXTURE_QITEMS', '').strip()
    if env_qitems:
        return [q.strip() for q in env_qitems.split(',') if q.strip()]
    return []


def main():
    parser = argparse.ArgumentParser(description='Mirror OpenRig queue transitions to Antares Core')
    parser.add_argument('--qitem', action='append', default=[], help='Queue item ID to mirror (repeatable)')
    parser.add_argument('--source-instance', default=None, help='Source instance label (default: PILOT_SOURCE_INSTANCE or openrig-isolated-pilot)')
    parser.add_argument('--verify-only', action='store_true', help='Read back and verify existing receipts without POST')
    args = parser.parse_args()

    qitems = _resolve_qitems(args.qitem)
    if not qitems:
        raise SystemExit('mirror.py requires at least one --qitem or PILOT_FIXTURE_QITEMS')

    base = resolve_base()
    rig_bin = str(get_rig_bin())
    counts = {'created': 0, 'unchanged': 0, 'verified': 0}
    # Build and validate every entity before the first POST, so an invalid transition never
    # leaves earlier transitions of the same run in the create-only store.
    entities = []
    for qid in qitems:
        out = subprocess.check_output([rig_bin, 'queue', 'transitions', qid, '--json'], text=True, timeout=15)
        transitions, transition_tokens = strict_json_loads(out)
        for index, transition in enumerate(transitions):
            check_journal_identity({**{k: transition[k] for k in FIELDS if k in transition and transition[k] is not None}, 'sourceInstance': get_source_instance(args.source_instance)} if isinstance(transition, dict) else transition, tokens=transition_tokens, prefix=(index,))
            e = entity(transition, source_instance=args.source_instance)
            validate_serialized_entity(e)
            entities.append(e)
    for e in entities:
            if not args.verify_only:
                code, body = call('POST', base, e)
                if code == 201:
                    counts['created'] += 1
                elif code == 409:
                    counts['unchanged'] += 1
                else:
                    raise RuntimeError(f'POST returned {code}: {body[:300]}')
            check(e, base_url=base)
            counts['verified'] += 1
    print(canonical(counts))



# Commit 18 receipt-domain closure. One strict JSON reader for producers, projectors and readers.
# It rejects duplicate object keys at any depth (json.loads and JSON.parse silently keep the last
# one) and records the raw number token at every object path, because json.loads turns -0 into 0.
# Shared explicit JSON container nesting bound enforced identically in Python and Node (server.mjs).
MAX_JSON_NESTING_DEPTH = 64
RAW_INTEGER_TOKEN_RE = re.compile(r'-?(0|[1-9][0-9]*)')
TELEMETRY_IDENTITY_PATHS = (
    ('source', 'hostId'), ('source', 'bootEpoch'), ('source', 'sequenceSpaceId'),
    ('metadata', 'seq'), ('metadata', 'transitionId'),
)
JOURNAL_IDENTITY_FIELDS = ('sourceInstance', 'transitionId', 'qitemId')


class StrictJsonError(RuntimeError):
    """Stored or upstream JSON is outside the admitted receipt domain."""


def _reject_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise StrictJsonError(f'duplicate JSON key {key!r}')
        obj[key] = value
    return obj


def _reject_nonfinite_constant(token):
    raise StrictJsonError(f'non-finite JSON constant {token!r} is outside RFC 8259')


def _parse_finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise StrictJsonError(f'non-finite JSON number {token[:40]!r} is outside the receipt domain')
    return value


def _parse_finite_int(token):
    value = int(token)
    try:
        float(value)
    except OverflowError:
        raise StrictJsonError(f'JSON integer {token[:40]!r} is outside the finite double range') from None
    return value


def check_json_nesting_depth(text, max_depth=MAX_JSON_NESTING_DEPTH):
    """Iteratively enforce the shared JSON container nesting bound before recursive parsing."""
    depth = 0
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == '{' or ch == '[':
            depth += 1
            if depth > max_depth:
                raise StrictJsonError(f'JSON nesting depth exceeds limit {max_depth}')
        elif ch == '}' or ch == ']':
            if depth > 0:
                depth -= 1


def strict_json_loads(text):
    """Parse RFC 8259 JSON text, rejecting duplicate keys, non-finite numbers, and excessive nesting.

    Returns (value, number_tokens_by_path).
    """
    if isinstance(text, bytes):
        try:
            text = text.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise StrictJsonError(f'JSON text is not UTF-8: {exc}') from None
    if not isinstance(text, str):
        raise StrictJsonError('JSON text must be a string')
    check_json_nesting_depth(text)
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite_constant,
            parse_float=_parse_finite_float,
            parse_int=_parse_finite_int,
        )
    except StrictJsonError:
        raise
    except (ValueError, RecursionError) as exc:
        raise StrictJsonError(f'invalid JSON: {exc}') from None
    return value, raw_number_tokens(text)


def raw_number_tokens(text):
    """Map each object path tuple to its raw JSON number token."""
    check_json_nesting_depth(text)
    decoder = json.JSONDecoder(
        parse_constant=_reject_nonfinite_constant,
        parse_float=_parse_finite_float,
        parse_int=_parse_finite_int,
    )
    tokens = {}

    def walk(i, cur):
        n = len(text)
        while i < n and text[i] in ' \t\n\r':
            i += 1
        c = text[i]
        if c == '{':
            i += 1
            while True:
                while text[i] in ' \t\n\r':
                    i += 1
                if text[i] == '}':
                    return i + 1
                key, i = decoder.raw_decode(text, i)
                while text[i] in ' \t\n\r' or text[i] == ':':
                    i += 1
                i = walk(i, cur + (key,))
                while text[i] in ' \t\n\r':
                    i += 1
                if text[i] == ',':
                    i += 1
                    continue
                return i + 1
        if c == '[':
            i += 1
            idx = 0
            while True:
                while text[i] in ' \t\n\r':
                    i += 1
                if text[i] == ']':
                    return i + 1
                i = walk(i, cur + (idx,))
                idx += 1
                while text[i] in ' \t\n\r':
                    i += 1
                if text[i] == ',':
                    i += 1
                    continue
                return i + 1
        _, end = decoder.raw_decode(text, i)
        if c == '-' or c.isdigit():
            tokens[cur] = text[i:end]
        return end

    try:
        walk(0, ())
    except RecursionError as exc:
        raise StrictJsonError(f'JSON nesting depth exceeds limit {MAX_JSON_NESTING_DEPTH}: {exc}') from None
    return tokens


def raw_integer_token_ok(token, nonnegative=False):
    """Plain integer syntax only: no -0, fraction, exponent, plus sign or leading zeros."""
    if RAW_INTEGER_TOKEN_RE.fullmatch(token) is None or token == '-0':
        return False
    return not (nonnegative and token.startswith('-'))


def check_identity_tokens(tokens, paths, prefix=()):
    """Reject a number token at an identity path that is not a plain safe integer literal."""
    for path in paths:
        token = tokens.get(prefix + path)
        if token is None:
            continue
        if not raw_integer_token_ok(token) or abs(int(token)) > JS_SAFE_INT:
            shown = '/' + '/'.join(str(part) for part in prefix + path)
            raise StrictJsonError(f'identity field {shown} is outside the admitted domain: non-integer number token {token}')


def check_gap_count_token(tokens, prefix=('coverage',)):
    token = tokens.get(prefix + ('gapCount',))
    if token is not None and not raw_integer_token_ok(token, nonnegative=True):
        raise StrictJsonError('coverage.gapCount must be a non-negative integer')


def check_coverage_shape(cov):
    """Consumer contract for a coverage body: non-negative safe integer gapCount, gaps list of objects with string code."""
    if not isinstance(cov, dict):
        raise StrictJsonError('coverage must be an object')
    gap = cov.get('gapCount')
    if isinstance(gap, bool) or not isinstance(gap, int) or gap < 0 or gap > JS_SAFE_INT:
        raise StrictJsonError('coverage.gapCount must be a non-negative integer')
    gaps = cov.get('gaps')
    if not isinstance(gaps, list) or any(not isinstance(g, dict) or not isinstance(g.get('code'), str) for g in gaps):
        raise StrictJsonError('coverage.gaps must be a list of objects with string code')
    return cov

if __name__ == '__main__':
    main()

