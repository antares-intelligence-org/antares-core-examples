"""TOP projection of bounded retained telemetry metadata, not claims of authenticated actions.
An observed telemetry row is an Observation, and its separately versioned Log carries the receipt.
"""
import hashlib, json, os, pathlib
from rdflib import Graph, Literal, Namespace, RDF, URIRef, XSD
from pyshacl import validate
import mirror
import example_timestamps

P = pathlib.Path(__file__).resolve().parent
TOP = Namespace('https://top.scientix.ai/v1#')
PROV = Namespace('http://www.w3.org/ns/prov#')
EX = Namespace('https://example.org/openrig-pilot#')


def get_top_dir():
    override = os.environ.get('PILOT_TOP_DIR')
    return pathlib.Path(override) if override else (P / 'top')


def main():
    top_dir = get_top_dir()
    rows = mirror.fetch_all_entities('OpenRigTelemetryV2', options='sysAttrs')
    g = Graph()
    g.bind('top', TOP)
    g.bind('prov', PROV)
    g.bind('ex', EX)

    if not rows:
        top_dir.mkdir(parents=True, exist_ok=True)
        (top_dir / 'telemetry-projection.ttl').write_text(g.serialize(format='turtle'))
        print(json.dumps({'retainedMetadataRows': 0, 'triples': 0, 'shaclConforms': True, 'payloads': 'not_read', 'fullHistory': 'unknown'}))
        return

    rows.sort(key=lambda r: (mirror.utc_timestamp_nanos(r['createdAt']), r['id']))

    def a(s, p, o):
        g.add((s, p, o))

    def e(s, t, at, status):
        a(s, RDF.type, t)
        a(s, TOP.identifier, Literal(str(s), datatype=XSD.anyURI))
        a(s, TOP.observedAt, Literal(at, datatype=XSD.dateTime))
        a(s, TOP.status, Literal(status, datatype=XSD.string))

    recorder = URIRef('urn:ngsi-ld:Recorder:openrig-pilot-telemetry-connector')
    e(recorder, TOP.AutonomousAgent, rows[0]['createdAt'], 'recording-synthetic-evidence')
    example_timestamps.add_timestamp_fields(g, recorder, recorded_at=rows[0]['createdAt'])

    projected_keys = set()
    for row in rows:
        text = row['sourceMetadata']['value']
        data, tokens = mirror.strict_json_loads(text)
        mirror.check_identity_tokens(tokens, mirror.TELEMETRY_IDENTITY_PATHS)
        rec = row['receiptDigest']['value']
        if hashlib.sha256(text.encode()).hexdigest() != rec:
            raise RuntimeError(f'tampered receiptDigest on {row["id"]}')
        # eventKind and streamName are separate Core attributes outside receiptDigest.
        # Derive the projected kind from the digest-covered metadata and fail closed on
        # any disagreement, matching studio_evidence.py and server.mjs.
        meta = data.get('metadata')
        if not isinstance(meta, dict):
            raise RuntimeError(f'malformed covered metadata on {row["id"]}')
        covered_kind = meta.get('type') or meta.get('state')
        kind_attr = row.get('eventKind')
        kind_value = kind_attr.get('value') if isinstance(kind_attr, dict) else None
        if not isinstance(covered_kind, str) or not covered_kind or not isinstance(kind_value, str) or kind_value != covered_kind:
            raise RuntimeError(f'eventKind disagrees with digest-covered metadata on {row["id"]}')
        stream_attr = row.get('streamName')
        if stream_attr is not None:
            stream_value = stream_attr.get('value') if isinstance(stream_attr, dict) else None
            if not isinstance(stream_value, str) or stream_value != data.get('stream'):
                raise RuntimeError(f'streamName disagrees with digest-covered metadata on {row["id"]}')
        at = meta['createdAt']
        recorded = row['createdAt']
        k = mirror.producer_node_key(row['id'], 'OpenRigTelemetryV2', mirror.telemetry_producer_key(data))
        if k in projected_keys:
            raise RuntimeError(f'duplicate Core identity {row["id"]}')
        projected_keys.add(k)
        obs = URIRef('urn:ngsi-ld:TelemetryObservation:' + k)
        ev = URIRef('urn:ngsi-ld:TelemetryEvidence:' + k)
        series = URIRef('urn:ngsi-ld:VersionSeries:telemetry-' + k)

        e(obs, TOP.Observation, at, 'observed')
        a(obs, TOP.recordedAt, Literal(recorded, datatype=XSD.dateTime))
        a(obs, PROV.wasAttributedTo, recorder)
        a(obs, EX.sourceEventKind, Literal(covered_kind))
        a(obs, EX.sourceStream, Literal(data['stream']))
        a(obs, EX.sourceIdentityStatus, Literal('source metadata; actor not authenticated'))
        a(obs, EX.sourceCoreEntity, URIRef(row['id']))

        e(ev, TOP.Log, at, 'recorded')
        a(ev, RDF.type, TOP.Versioned)
        a(series, RDF.type, EX.VersionSeries)  # example namespace: TOP does not define VersionSeries
        a(ev, PROV.specializationOf, series)
        a(ev, TOP.validFrom, Literal(at, datatype=XSD.dateTime))
        a(ev, TOP.recordedAt, Literal(recorded, datatype=XSD.dateTime))
        a(ev, TOP.integrityHash, Literal(rec))
        a(ev, TOP.verifiesOutcome, obs)
        a(ev, PROV.wasAttributedTo, recorder)
        a(ev, EX.sourceCoreEntity, URIRef(row['id']))
        original = meta.get('originalTimestamp')
        for node in (obs, ev):
            example_timestamps.add_timestamp_fields(
                g, node,
                source_ts=original if isinstance(original, str) and original else None,
                recorded_at=recorded,
                telemetry=True,
            )
            a(node, EX.normalizedSourceTimestamp, Literal(str(at)))

    shapes = Graph().parse(top_dir / 'shapes.ttl', format='turtle')
    ok, _, txt = validate(g, shacl_graph=shapes, ont_graph=shapes, inference='rdfs')
    if not ok:
        raise RuntimeError(f'SHACL validation failed:\n{txt}')
    top_dir.mkdir(parents=True, exist_ok=True)
    (top_dir / 'telemetry-projection.ttl').write_text(g.serialize(format='turtle'))
    print(json.dumps({
        'retainedMetadataRows': len(rows),
        'triples': len(g),
        'shaclConforms': bool(ok),
        'payloads': 'not_read',
        'fullHistory': 'unknown',
    }))


if __name__ == '__main__':
    main()
