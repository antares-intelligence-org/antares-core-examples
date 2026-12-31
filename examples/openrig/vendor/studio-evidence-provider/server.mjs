import http from 'node:http';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';

const DEFAULT_BASE = 'http://127.0.0.1:11027/ngsi-ld/v1/entities';
const TOP = 'https://top.scientix.ai/v1#';
const EX = 'https://example.org/openrig-pilot#';
const PAGE_SIZE = 200;
const MAX_PAGES = 1000;
const UTC_ISO_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,9}))?Z$/;

const sha = s => createHash('sha256').update(s).digest('hex');

class EvidenceError extends Error {
  constructor(errorClass, message) {
    super(message);
    this.errorClass = errorClass;
  }
}

class TransportError extends EvidenceError {
  constructor(message) {
    super('transport_error', message);
  }
}

class ProjectionMissingError extends EvidenceError {
  constructor(message) {
    super('projection_missing', message);
  }
}

class IntegrityError extends EvidenceError {
  constructor(message) {
    super('integrity_error', message);
  }
}

export function parseStrictUtcIso(value) {
  if (typeof value !== 'string') return null;
  const match = UTC_ISO_RE.exec(value);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  const second = Number(match[6]);
  const nanos = match[7] ? BigInt(match[7].padEnd(9, '0')) : 0n;
  if (month < 1 || month > 12 || day < 1 || day > 31) return null;
  if (hour > 23 || minute > 59 || second > 59) return null;
  if (year < 1 || year > 9999) return null;
  // setUTCFullYear, not Date.UTC: Date.UTC maps years 0..99 to 1900..1999, which rejected every
  // year below 0100 that Python datetime (years 1..9999) accepts.
  const dt = new Date(0);
  dt.setUTCFullYear(year, month - 1, day);
  dt.setUTCHours(hour, minute, second, 0);
  if (
    dt.getUTCFullYear() !== year ||
    dt.getUTCMonth() + 1 !== month ||
    dt.getUTCDate() !== day ||
    dt.getUTCHours() !== hour ||
    dt.getUTCMinutes() !== minute ||
    dt.getUTCSeconds() !== second
  ) {
    return null;
  }
  // Exact integer nanoseconds since the epoch: no millisecond truncation, so Python and Node
  // compare and sort observedAt and recordedAt at the same sub-second precision (up to 9 digits).
  return BigInt(dt.getTime() / 1000) * 1000000000n + nanos;
}

function send(res, status, data) {
  res.writeHead(status, {
    'Content-Type': 'application/json',
    'Cache-Control': 'no-store',
    'X-Content-Type-Options': 'nosniff',
  });
  res.end(JSON.stringify(data));
}

const LOOPBACK_HOSTS = new Set(['127.0.0.1', 'localhost', '[::1]']);

function validateCoreUrl(rawUrl) {
  let parsed;
  try {
    parsed = new URL(rawUrl);
  } catch {
    throw new Error(`Invalid Core URL: ${rawUrl}`);
  }
  if (parsed.protocol !== 'http:' || parsed.username || parsed.password || !LOOPBACK_HOSTS.has(parsed.hostname)) {
    throw new Error(`Core URL must use http:// on loopback only: ${rawUrl}`);
  }
  return rawUrl.replace(/\/+$/, '');
}

// Producers write ids as urn:ngsi-ld:OpenRigTelemetryV2:<64 lowercase hex>. The TOP node
// suffix is that digest; the final colon segment alone can collide across distinct ids.
const CANONICAL_TELEMETRY_ID = /^urn:ngsi-ld:OpenRigTelemetryV2:([0-9a-f]{64})$/;
function canonicalNodeKey(id) {
  const match = typeof id === 'string' ? CANONICAL_TELEMETRY_ID.exec(id) : null;
  if (!match) throw new IntegrityError('Non-canonical Core identity');
  return match[1];
}

// Shared explicit Unicode code-point string comparator (matches Python sorted()).
function compareCodePoints(a, b) {
  const x = Array.from(a), y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i += 1) {
    const d = x[i].codePointAt(0) - y[i].codePointAt(0);
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

// Python json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False), the producer digest input.
export function canonicalJson(value) {
  if (Array.isArray(value)) return '[' + value.map(canonicalJson).join(',') + ']';
  if (value !== null && typeof value === 'object') {
    const keys = Object.keys(value).sort(compareCodePoints);
    return '{' + keys.map(k => JSON.stringify(k) + ':' + canonicalJson(value[k])).join(',') + '}';
  }
  if (typeof value === 'number' && !Number.isFinite(value)) throw new IntegrityError('Non-finite number in telemetry metadata');
  return JSON.stringify(value);
}

function identityValueOk(value, allowNull = false) {
  if (value === null) return allowNull;
  // Only Unicode scalar values, matching mirror.identity_value_ok: unpaired surrogates are rejected.
  if (typeof value === 'string') return value !== '' && value.isWellFormed();
  if (typeof value === 'number') return Number.isSafeInteger(value);
  return false;
}

function requireIdentityValue(value, field, allowNull = false) {
  if (!identityValueOk(value, allowNull)) throw new IntegrityError(`identity field ${field} is outside the admitted domain`);
}

// Number.isSafeInteger cannot tell the token 1.0 (a Python float) from 1, and JSON.parse turns
// 1.0 into 1, 1e2 into 100 and -0 into 0. Walk the raw stored text, record every number token by
// object path, and reject a token at an identity path that is not a plain non-negative-zero
// integer literal, so Node refuses exactly the identity values Python refuses.
// Shared explicit JSON container nesting bound enforced identically in Python (mirror.py) and Node.
export const MAX_JSON_NESTING_DEPTH = 64;

function checkJsonNestingDepth(text, maxDepth = MAX_JSON_NESTING_DEPTH) {
  let depth = 0;
  let inString = false;
  let escaped = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (inString) {
      if (escaped) {
        escaped = false;
      } else if (ch === '\\') {
        escaped = true;
      } else if (ch === '"') {
        inString = false;
      }
    } else if (ch === '"') {
      inString = true;
    } else if (ch === '{' || ch === '[') {
      depth += 1;
      if (depth > maxDepth) {
        throw new IntegrityError(`JSON nesting depth exceeds limit ${maxDepth}`);
      }
    } else if (ch === '}' || ch === ']') {
      if (depth > 0) depth -= 1;
    }
  }
}

function strictJsonParse(text) {
  if (typeof text !== 'string') throw new IntegrityError('JSON text must be a string');
  checkJsonNestingDepth(text);
  let parsed;
  try {
    parsed = JSON.parse(text, (_key, v) => {
      if (typeof v === 'number' && !Number.isFinite(v)) {
        throw new IntegrityError('Non-finite JSON number is outside the receipt domain');
      }
      return v;
    });
  } catch (err) {
    if (err instanceof IntegrityError) throw err;
    throw new IntegrityError('Invalid JSON');
  }
  const tokens = numberTokensByPath(text);
  return { parsed, tokens };
}

function numberTokensByPath(text) {
  checkJsonNestingDepth(text);
  const tokens = new Map();
  let i = 0;
  const ws = () => { while (i < text.length && ' \t\n\r'.includes(text[i])) i += 1; };
  const str = () => {
    const startAt = i;
    i += 1;
    while (i < text.length && text[i] !== '"') { if (text[i] === '\\') i += 1; i += 1; }
    i += 1;
    return JSON.parse(text.slice(startAt, i));
  };
  const value = (path) => {
    ws();
    const c = text[i];
    if (c === '{') {
      i += 1; ws();
      if (text[i] === '}') { i += 1; return; }
      const seenKeys = new Set();
      for (;;) {
        ws();
        const k = str(); ws(); i += 1; // key and ':'
        // JSON.parse keeps the last duplicate key; Python strict_json_loads rejects it, so Node does too.
        if (seenKeys.has(k)) throw new IntegrityError(`duplicate JSON key ${JSON.stringify(k)}`);
        seenKeys.add(k);
        value(path + '/' + k.replace(/~/g, '~0').replace(/\//g, '~1'));
        ws();
        if (text[i] === ',') { i += 1; continue; }
        i += 1; return;
      }
    }
    if (c === '[') {
      i += 1; ws();
      let idx = 0;
      if (text[i] === ']') { i += 1; return; }
      for (;;) {
        value(path + '/' + idx); idx += 1; ws();
        if (text[i] === ',') { i += 1; continue; }
        i += 1; return;
      }
    }
    if (c === '"') { str(); return; }
    if (c === '-' || (c >= '0' && c <= '9')) {
      const startAt = i;
      i += 1;
      while (i < text.length && /[0-9eE+.\-]/.test(text[i])) i += 1;
      tokens.set(path, text.slice(startAt, i));
      return;
    }
    while (i < text.length && /[a-z]/.test(text[i])) i += 1; // true, false, null
  };
  value('');
  return tokens;
}

// coverage identity is the producer digest, and the producer stores mirror.canonical(receipt).
// Rebuild that canonical text from the raw stored text so number lexemes survive: JSON.parse turns 1.0
// into 1 and -0.0 into 0, and rounds integers above 2^53. Output matches Python
// json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False) byte for byte.
function pythonFloatRepr(v) {
  if (Object.is(v, -0)) return '-0.0';
  if (v === 0) return '0.0';
  const neg = v < 0;
  const [mant, expStr] = Math.abs(v).toExponential().split('e');
  const digits = mant.replace('.', '');
  const decpt = Number(expStr) + 1;
  let out;
  if (decpt <= -4 || decpt > 16) {
    const m = digits.length > 1 ? digits[0] + '.' + digits.slice(1) : digits;
    const e = decpt - 1;
    out = m + 'e' + (e < 0 ? '-' : '+') + String(Math.abs(e)).padStart(2, '0');
  } else if (decpt <= 0) {
    out = '0.' + '0'.repeat(-decpt) + digits;
  } else if (decpt >= digits.length) {
    out = digits + '0'.repeat(decpt - digits.length) + '.0';
  } else {
    out = digits.slice(0, decpt) + '.' + digits.slice(decpt);
  }
  return (neg ? '-' : '') + out;
}

function pythonCanonicalNumber(token) {
  if (/^-?(?:0|[1-9][0-9]*)$/.test(token)) return token === '-0' ? '0' : token;
  const v = Number(token);
  if (!Number.isFinite(v)) throw new IntegrityError('Non-finite JSON number is outside the receipt domain');
  return pythonFloatRepr(v);
}

function pythonCanonicalString(s) {
  let out = '"';
  for (const ch of s) {
    const c = ch.codePointAt(0);
    if (ch === '"') out += '\\"';
    else if (ch === '\\') out += '\\\\';
    else if (ch === '\b') out += '\\b';
    else if (ch === '\t') out += '\\t';
    else if (ch === '\n') out += '\\n';
    else if (ch === '\f') out += '\\f';
    else if (ch === '\r') out += '\\r';
    else if (c < 0x20) out += '\\u' + c.toString(16).padStart(4, '0');
    else out += ch; // ensure_ascii=False: DEL, non-ASCII, astral characters and lone surrogates stay literal
  }
  return out + '"';
}

export function pythonCanonicalFromText(text) {
  let i = 0;
  const ws = () => { while (i < text.length && ' \t\n\r'.includes(text[i])) i += 1; };
  const str = () => {
    const startAt = i;
    i += 1;
    while (i < text.length && text[i] !== '"') { if (text[i] === '\\') i += 1; i += 1; }
    i += 1;
    return JSON.parse(text.slice(startAt, i));
  };
  const value = () => {
    ws();
    const c = text[i];
    if (c === '{') {
      i += 1; ws();
      const entries = [];
      if (text[i] === '}') { i += 1; return '{}'; }
      for (;;) {
        ws();
        const k = str(); ws(); i += 1;
        entries.push([k, value()]);
        ws();
        if (text[i] === ',') { i += 1; continue; }
        i += 1; break;
      }
      entries.sort((a, b) => compareCodePoints(a[0], b[0]));
      return '{' + entries.map(([k, v]) => pythonCanonicalString(k) + ':' + v).join(',') + '}';
    }
    if (c === '[') {
      i += 1; ws();
      const items = [];
      if (text[i] === ']') { i += 1; return '[]'; }
      for (;;) {
        items.push(value()); ws();
        if (text[i] === ',') { i += 1; continue; }
        i += 1; break;
      }
      return '[' + items.join(',') + ']';
    }
    if (c === '"') return pythonCanonicalString(str());
    if (c === '-' || (c >= '0' && c <= '9')) {
      const startAt = i;
      i += 1;
      while (i < text.length && /[0-9eE+.\-]/.test(text[i])) i += 1;
      return pythonCanonicalNumber(text.slice(startAt, i));
    }
    if (text.startsWith('true', i)) { i += 4; return 'true'; }
    if (text.startsWith('false', i)) { i += 5; return 'false'; }
    if (text.startsWith('null', i)) { i += 4; return 'null'; }
    throw new IntegrityError('Invalid JSON');
  };
  const out = value();
  ws();
  if (i !== text.length) throw new IntegrityError('Invalid JSON');
  return out;
}

const CANONICAL_COVERAGE_ID = /^urn:ngsi-ld:OpenRigCoverage:([0-9a-f]{64})$/;

function coverageGapTotal(coverage) {
  // Exact aggregate bounded to the safe-integer range, matching studio_evidence.coverage_gap_total.
  const total = coverage.reduce((n, x) => n + BigInt(x.coverage.gapCount), 0n);
  if (total > BigInt(Number.MAX_SAFE_INTEGER)) throw new IntegrityError(`coverageGaps aggregate ${total} exceeds the safe integer range`);
  return Number(total);
}

function assertIntegerTokensAt(textOrTokens, paths) {
  if (textOrTokens == null) return;
  const tokens = textOrTokens instanceof Map ? textOrTokens : numberTokensByPath(textOrTokens);
  for (const p of paths) {
    if (!tokens.has(p)) continue;
    const token = tokens.get(p);
    if (!/^-?(0|[1-9][0-9]*)$/.test(token) || token === '-0') {
      throw new IntegrityError(`identity field ${p} has non-integer number token ${token}`);
    }
  }
}

const TELEMETRY_SOURCE_KEYS = ['hostId', 'bootEpoch', 'sequenceSpaceId'];

function checkTelemetryIdentity(envelope, text) {
  assertIntegerTokensAt(text, ['/source/hostId', '/source/bootEpoch', '/source/sequenceSpaceId', '/metadata/seq', '/metadata/transitionId']);
  const src = envelope?.source;
  if (!src || typeof src !== 'object' || Array.isArray(src)) throw new IntegrityError('Telemetry envelope lacks source object');
  const extra = Object.keys(src).filter(k => !TELEMETRY_SOURCE_KEYS.includes(k));
  if (extra.length) throw new IntegrityError('Telemetry source has unknown identity keys');
  if (!Object.hasOwn(src, 'hostId')) throw new IntegrityError('Telemetry source lacks hostId');
  requireIdentityValue(src.hostId, 'source.hostId');
  // bootEpoch and sequenceSpaceId may be absent or null: the producer stores an omitted field as null.
  for (const field of ['bootEpoch', 'sequenceSpaceId']) {
    if (Object.hasOwn(src, field)) requireIdentityValue(src[field], 'source.' + field, true);
  }
  const stream = envelope.stream;
  if (typeof stream === 'string' && Object.hasOwn(TELEMETRY_STREAM_KEYS, stream)) {
    const name = TELEMETRY_STREAM_KEYS[stream];
    requireIdentityValue(envelope.metadata?.[name], `metadata.${name}`);
  }
}

const TELEMETRY_STREAM_KEYS = { events: 'seq', transitions: 'transitionId' };

// telemetry_export.py derives the id suffix as digest({source, stream, key}); key is metadata.seq
// for events and metadata.transitionId for transitions. A shaped id that is not this digest was
// not generated by the producer.
function telemetryProducerKey(envelope, text) {
  const src = envelope?.source;
  if (!src || typeof src !== 'object' || Array.isArray(src) || !Object.hasOwn(src, 'hostId')) {
    throw new IntegrityError('Telemetry envelope lacks source.hostId');
  }
  const stream = envelope.stream;
  if (typeof stream !== 'string' || !Object.hasOwn(TELEMETRY_STREAM_KEYS, stream)) {
    throw new IntegrityError('Telemetry envelope has unknown stream');
  }
  const meta = envelope.metadata;
  if (!meta || typeof meta !== 'object' || Array.isArray(meta)) throw new IntegrityError('Telemetry envelope lacks metadata object');
  checkTelemetryIdentity(envelope, text);
  const key = meta[TELEMETRY_STREAM_KEYS[stream]];
  return sha(canonicalJson({ source: src, stream, key }));
}

function producerNodeKey(id, expectedKey) {
  const key = canonicalNodeKey(id);
  if (key !== expectedKey) throw new IntegrityError('Core identity does not match its producer identity');
  return key;
}

export function createEvidenceServer(options = {}) {
  const base = validateCoreUrl(options.coreUrl || process.env.PILOT_CORE_URL || DEFAULT_BASE);
  const fetchImpl = options.fetchImpl || fetch;
  const logError = options.logError || (line => console.error(line));

  const getJson = async (url, { notFoundAsProjectionMissing = false } = {}) => {
    let r;
    try {
      r = await fetchImpl(url, { signal: AbortSignal.timeout(5000), redirect: 'manual' });
    } catch {
      throw new TransportError('Backing Core unavailable');
    }
    if (r.status >= 300 && r.status < 400) {
      throw new TransportError('Upstream redirect refused');
    }
    if (notFoundAsProjectionMissing && r.status === 404) {
      throw new ProjectionMissingError('Projected evidence missing');
    }
    if (!r.ok) {
      throw new TransportError('Backing Core unavailable');
    }
    let bytes;
    try {
      bytes = await r.arrayBuffer();
    } catch {
      throw new TransportError('Backing Core unavailable');
    }
    // r.text() strips a leading BOM and replaces invalid UTF-8. Decode the raw bytes
    // strictly and keep a BOM, so both cases fail here the way Python strict_json_loads fails them.
    let text;
    try {
      text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes);
    } catch {
      throw new IntegrityError('Core response is not valid UTF-8');
    }
    // the outer Core response gets the same shared nesting bound and duplicate-key
    // rejection as the stored receipts, so Node refuses what Python strict_json_loads refuses.
    try {
      checkJsonNestingDepth(text);
    } catch (err) {
      if (err instanceof IntegrityError) throw err;
      throw new IntegrityError('Outer Core response failed the JSON nesting bound');
    }
    // a 200 response whose body is not JSON is a corrupt payload, not an
    // unavailable Core. Fetch, status and redirect failures above stay transport_error.
    let parsed;
    try {
      parsed = JSON.parse(text);
    } catch {
      throw new IntegrityError('Invalid JSON from backing Core');
    }
    try {
      numberTokensByPath(text);
    } catch (err) {
      if (err instanceof IntegrityError) throw err;
      throw new IntegrityError('Outer Core response is not strict JSON');
    }
    // Scan raw tokens so a duplicate key cannot hide an earlier non-finite number.
    const tokenRe = /"(?:[^"\\]|\\[\s\S])*"|-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?/g;
    for (const match of text.matchAll(tokenRe)) {
      const token = match[0];
      if (token[0] !== '"' && !Number.isFinite(Number(token))) {
        throw new IntegrityError('Non-finite JSON number from backing Core');
      }
    }
    return parsed;
  };

  const byType = async entityType => {
    // Ends only on an empty page. Repeated ids, malformed rows, or oversized pages throw,
    // so the handler degrades instead of reporting partial counts as verified.
    const results = [];
    const seen = new Set();
    let offset = 0;
    for (let pageIndex = 0; pageIndex < MAX_PAGES; pageIndex += 1) {
      const params = new URLSearchParams({
        type: entityType,
        limit: String(PAGE_SIZE),
        offset: String(offset),
        options: 'sysAttrs',
      });
      const page = await getJson(base + '?' + params);
      if (!Array.isArray(page)) throw new IntegrityError('Unexpected Core response shape');
      if (page.length === 0) return results;
      if (page.length > PAGE_SIZE) throw new IntegrityError('Core page exceeded requested limit');
      for (const row of page) {
        if (!row || typeof row.id !== 'string' || !row.id) throw new IntegrityError('Core row without a string id');
        if (seen.has(row.id)) throw new IntegrityError('Core pagination repeated an entity id; failing closed');
        seen.add(row.id);
        results.push(row);
      }
      offset += page.length;
    }
    throw new TransportError('Source pagination limit reached without an empty page');
  };

  return http.createServer(async (req, res) => {
    try {
      const u = new URL(req.url, 'http://127.0.0.1');
      if (u.pathname !== '/api/antares-evidence') {
        return send(res, 404, { ok: false, error: 'Unknown route' });
      }
      if (req.method !== 'GET') {
        return send(res, 405, { ok: false, error: 'Read only' });
      }
      const cutoff = name => {
        const values = u.searchParams.getAll(name);
        if (values.length > 1) return { error: true };
        if (values.length === 0) return { ns: null };
        if (values[0] === '') return { error: true };
        const ms = parseStrictUtcIso(values[0]);
        return ms === null ? { error: true } : { ns: ms };
      };
      const obsCut = cutoff('observedThrough');
      const recCut = cutoff('recordedThrough');
      if (obsCut.error || recCut.error) {
        return send(res, 400, { ok: false, error: 'Use one valid calendar ISO UTC cutoff ending in Z per parameter' });
      }
      const obsNs = obsCut.ns;
      const recNs = recCut.ns;

      const [rows, cov] = await Promise.all([byType('OpenRigTelemetryV2'), byType('OpenRigCoverage')]);
      const items = [];
      const seenKeys = new Set();
      const seenCoverageIds = new Set();
      const coverage = cov.map(c => {
        const text = c?.coverageReceipt?.value;
        const digest = c?.receiptDigest?.value;
        if (typeof text !== 'string' || typeof digest !== 'string') {
          throw new IntegrityError('Malformed coverage receipt');
        }
        // Node hashing replaces an unpaired surrogate with U+FFFD. Refuse it before hashing.
        if (!text.isWellFormed()) throw new IntegrityError('Coverage receipt is not well-formed Unicode');
        if (sha(text) !== digest) throw new IntegrityError('Coverage digest mismatch');
        // bind the coverage entity id to its receipt digest and refuse a repeated identity.
        const coverageId = c?.id;
        if (typeof coverageId !== 'string' || !CANONICAL_COVERAGE_ID.test(coverageId) || coverageId !== 'urn:ngsi-ld:OpenRigCoverage:' + digest) {
          throw new IntegrityError('Coverage identity does not match its receipt digest');
        }
        if (seenCoverageIds.has(coverageId)) throw new IntegrityError('Duplicate coverage identity');
        seenCoverageIds.add(coverageId);
        // gapCount gets the same raw integer token check as identity fields, so 1.0, 1e2 and -0 are
        // refused here exactly as Python refuses the floats and negative zero they decode to.
        const { parsed, tokens } = strictJsonParse(text);
        // only the producer serialization counts, so a pretty-printed or otherwise
        // re-encoded copy of a stored receipt cannot be counted as a second coverage window.
        let canonicalText;
        try {
          canonicalText = pythonCanonicalFromText(text);
        } catch (err) {
          if (err instanceof IntegrityError) throw err;
          throw new IntegrityError('Coverage receipt cannot be canonicalized');
        }
        if (canonicalText !== text) throw new IntegrityError('Coverage receipt is not the producer canonical text');
        assertIntegerTokensAt(tokens, ['/coverage/gapCount']);
        const body = parsed?.coverage;
        if (
          !parsed || typeof parsed !== 'object' ||
          !body || typeof body !== 'object' ||
          !Number.isSafeInteger(body.gapCount) || body.gapCount < 0 ||
          !Array.isArray(body.gaps) ||
          body.gaps.some(g => !g || typeof g !== 'object' || typeof g.code !== 'string')
        ) {
          throw new IntegrityError('Malformed coverage receipt structure');
        }
        return parsed;
      });

      for (const row of rows) {
        const text = row?.sourceMetadata?.value;
        if (typeof text !== 'string') throw new IntegrityError('Malformed telemetry metadata');
        // refuse an unpaired surrogate before hashing, matching the coverage reader.
        if (!text.isWellFormed()) throw new IntegrityError('sourceMetadata is not well-formed Unicode');
        const { parsed: d, tokens } = strictJsonParse(text);
        const stream = d?.stream;
        if (typeof stream !== 'string' || !stream) throw new IntegrityError('Missing telemetry stream');
        const m = d?.metadata;
        if (!m || typeof m !== 'object') throw new IntegrityError('Missing telemetry metadata object');
        const expectedKind = m.type || m.state;
        const eventKind = row?.eventKind?.value;
        if (typeof expectedKind !== 'string' || !expectedKind || typeof eventKind !== 'string' || eventKind !== expectedKind) {
          throw new IntegrityError('Event kind mismatch or missing');
        }
        if (row.streamName !== undefined && row?.streamName?.value !== stream) {
          throw new IntegrityError('Stream name mismatch');
        }
        const createdNs = parseStrictUtcIso(m.createdAt);
        const recordedNs = parseStrictUtcIso(row.createdAt);
        if (createdNs === null || recordedNs === null) throw new IntegrityError('Invalid stored timestamp');
        // Verify the stored metadata against its digest before any cutoff filter, so a tampered
        // row cannot hide outside the cutoff window. TOP linkage stays checked for selected rows.
        const storedDigest = row?.receiptDigest?.value;
        if (typeof storedDigest !== 'string' || !storedDigest || sha(text) !== storedDigest) {
          throw new IntegrityError('sourceMetadata does not match receiptDigest');
        }
        const key = producerNodeKey(row.id, telemetryProducerKey(d, tokens));
        if (seenKeys.has(key)) throw new IntegrityError('Duplicate Core identity');
        seenKeys.add(key);

        if ((obsNs !== null && createdNs > obsNs) || (recNs !== null && recordedNs > recNs)) continue;

        const eid = 'urn:ngsi-ld:TelemetryEvidence:' + key;
        const oid = 'urn:ngsi-ld:TelemetryObservation:' + key;
        const ev = await getJson(base + '/' + encodeURIComponent(eid), { notFoundAsProjectionMissing: true });
        const hash = row?.receiptDigest?.value;
        const valid =
          typeof hash === 'string' &&
          sha(text) === hash &&
          ev?.[TOP + 'integrityHash']?.value === hash &&
          ev?.[TOP + 'verifiesOutcome']?.object === oid &&
          ev?.[EX + 'sourceCoreEntity']?.object === row.id;
        if (!valid) throw new IntegrityError('Evidence linkage mismatch');

        items.push({
          eventId: row.id,
          eventKind,
          stream,
          observedAt: m.createdAt,
          recordedAt: row.createdAt,
          sourceActorLabel: m.actorSession ?? null,
          actorIdentityStatus: 'Source label only; not authenticated',
          receiptDigest: hash,
          receiptVerified: true,
          topEvidenceId: eid,
          topObservationId: oid,
        });
      }

      items.sort((a, b) => {
        const x = parseStrictUtcIso(a.observedAt), y = parseStrictUtcIso(b.observedAt);
        if (x !== y) return x < y ? -1 : 1;
        return a.eventId < b.eventId ? -1 : a.eventId > b.eventId ? 1 : 0;
      });
      send(res, 200, {
        ok: true,
        schema: 'openrig-antares-studio-evidence/v1',
        source: 'Retained synthetic metadata only',
        fullHistory: 'unknown',
        payloads: 'not_read',
        eventCount: items.length,
        verifiedReceipts: items.length,
        coverageReceiptCount: coverage.length,
        coverageGaps: coverageGapTotal(coverage),
        gapCodes: [...new Set(coverage.flatMap(x => x.coverage.gaps.map(g => g.code)))].sort(compareCodePoints),
        items,
      });
    } catch (err) {
      const errorClass = err instanceof EvidenceError ? err.errorClass : 'integrity_error';
      if (errorClass === 'integrity_error') {
        logError(JSON.stringify({
          ts: new Date().toISOString(),
          errorClass: 'integrity_error',
          event: 'evidence_verification_failed',
        }));
      }
      send(res, 200, {
        ok: false,
        errorClass,
        degraded: 'Evidence is unavailable or could not be verified. No history claim.',
      });
    }
  });
}

export function parsePortArg(argv) {
  const idx = argv.indexOf('--port');
  if (idx === -1 || idx + 1 >= argv.length) {
    throw new Error('Missing required --port argument');
  }
  const raw = argv[idx + 1];
  if (!/^\d+$/.test(raw)) {
    throw new Error(`Invalid --port value: ${raw}`);
  }
  const port = Number(raw);
  if (!Number.isInteger(port) || port < 0 || port > 65535) {
    throw new Error(`Port out of range (0..65535): ${port}`);
  }
  return port;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  let port;
  try {
    port = parsePortArg(process.argv);
  } catch (err) {
    console.error(err.message);
    process.exit(1);
  }
  createEvidenceServer().listen(port, '127.0.0.1');
}
