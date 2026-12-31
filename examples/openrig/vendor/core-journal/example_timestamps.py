"""Example-namespace timestamp provenance fields for the TOP projections.

Local change to the vendored pilot adapters: keeps the original timestamp strings
beside the typed TOP date-time values, which rdflib 7.6.0 rewrites (microsecond
truncation, +00:00 for UTC, added or removed trailing fractional zeros).
The original-value fields are plain string literals, never xsd:dateTime.
"""
import re
from rdflib import Literal, Namespace, URIRef, XSD

EX = Namespace('https://example.org/openrig-pilot#')

SOURCE_TS_RE = re.compile(
    r'^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?$'
)


def _parts(text):
    if not isinstance(text, str):
        return None
    return SOURCE_TS_RE.match(text)


def precision_label(text):
    m = _parts(text)
    if not m:
        return 'other'
    digits = len(m.group(3) or '')
    return {0: 'second', 3: 'millisecond', 6: 'microsecond', 9: 'nanosecond'}.get(digits, 'other')


def truncated(text):
    """True when nonzero fractional digits beyond the sixth would be discarded."""
    m = _parts(text)
    if not m:
        return False
    frac = m.group(3) or ''
    return len(frac) > 6 and frac[6:].strip('0') != ''


def timezone_assumed(text):
    """True when the original timestamp carries no timezone designator."""
    m = _parts(text)
    if not m:
        return False
    return m.group(4) is None


def add_timestamp_fields(graph, node, source_ts=None, recorded_at=None, telemetry=False):
    node = URIRef(node)
    if source_ts is not None:
        graph.add((node, EX.originalSourceTimestamp, Literal(str(source_ts))))
        graph.add((node, EX.sourceTimePrecision, Literal(precision_label(source_ts))))
        graph.add((node, EX.sourceTimeTruncated, Literal(truncated(source_ts))))
        if telemetry:
            graph.add((node, EX.sourceTimezoneAssumed, Literal(timezone_assumed(source_ts))))
    if recorded_at is not None:
        graph.add((node, EX.originalRecordedAt, Literal(str(recorded_at))))
