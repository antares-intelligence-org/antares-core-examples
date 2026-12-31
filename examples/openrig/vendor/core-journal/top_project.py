#!/usr/bin/env python3
"""RDF read projection of actual Core JournalEvents, using published TOP Core graph.
Synthetic only. Receipt is digest, not an electronic signature. Source actor labels
are declared and not attested by the source transport. Recorder attribution = connector.
"""
import argparse, json, os, pathlib
from rdflib import Graph, Literal, Namespace, URIRef, RDF, XSD
from pyshacl import validate
import mirror
import example_timestamps

ROOT = pathlib.Path(__file__).resolve().parent
TOP = Namespace('https://top.scientix.ai/v1#')
PROV = Namespace('http://www.w3.org/ns/prov#')
EX = Namespace('https://example.org/openrig-pilot#')


def get_top_dir(override=None):
    if override:
        return pathlib.Path(override)
    env_dir = os.environ.get('PILOT_TOP_DIR')
    return pathlib.Path(env_dir) if env_dir else (ROOT / 'top')


def project_journal_events(rows, shapes_path, out_ttl, out_validation, run_negative_control=True):
    g = Graph()
    g.bind('top', TOP)
    g.bind('prov', PROV)
    g.bind('ex', EX)

    def add(s, p, o):
        g.add((s, p, o))

    def entity(s, t, at, state):
        add(s, RDF.type, t)
        add(s, TOP.identifier, Literal(str(s), datatype=XSD.anyURI))
        add(s, TOP.observedAt, Literal(at, datatype=XSD.dateTime))
        add(s, TOP.status, Literal(state, datatype=XSD.string))

    def version(s, series, at, recorded):
        add(s, RDF.type, TOP.Versioned)
        add(series, RDF.type, EX.VersionSeries)  # example namespace: TOP does not define VersionSeries
        add(s, PROV.specializationOf, series)
        add(s, TOP.validFrom, Literal(at, datatype=XSD.dateTime))
        add(s, TOP.recordedAt, Literal(recorded, datatype=XSD.dateTime))

    count = {'activity': 0, 'statusChange': 0, 'observation': 0, 'evidence': 0}
    if not rows:
        out_ttl.parent.mkdir(parents=True, exist_ok=True)
        out_ttl.write_text(g.serialize(format='turtle'))
        out_validation.write_text('No JournalEvent rows to project')
        return {'coreRows': 0, 'triples': 0, **count, 'shaclConforms': True, 'negativeControl': 'skipped-empty'}

    ordered = sorted(rows, key=lambda row: (mirror.utc_timestamp_nanos(row['sourceEvent']['value']['ts']), str(row['sourceEvent']['value']['transitionId']), row['id']))
    recorder = URIRef('urn:ngsi-ld:Recorder:openrig-pilot-connector')
    entity(recorder, TOP.AutonomousAgent, ordered[0]['createdAt'], 'recording-synthetic-evidence')
    example_timestamps.add_timestamp_fields(g, recorder, recorded_at=ordered[0]['createdAt'])

    last = {}
    projected_keys = set()
    for row in ordered:
        source = row['sourceEvent']['value']
        at = source['ts']
        recorded = row['createdAt']
        if mirror.digest(source) != row['receiptDigest']['value']:
            raise RuntimeError(f'tampered receiptDigest on {row["id"]}')
        queue = source['qitemId']
        key = mirror.producer_node_key(row['id'], 'JournalEvent', mirror.journal_producer_key(source))
        if key in projected_keys:
            raise RuntimeError(f'duplicate Core identity {row["id"]}')
        projected_keys.add(key)
        activity = URIRef('urn:ngsi-ld:Activity:' + key)
        outcome = URIRef('urn:ngsi-ld:Outcome:' + key)
        evidence = URIRef('urn:ngsi-ld:TopEvidence:' + key)
        series = URIRef('urn:ngsi-ld:VersionSeries:' + key)
        oseries = URIRef('urn:ngsi-ld:VersionSeries:outcome-' + key)

        entity(activity, TOP.Activity, at, 'recorded')
        add(activity, TOP.startTime, Literal(at, datatype=XSD.dateTime))
        add(activity, EX.sourceActorLabel, Literal(source.get('actorSession', '')))
        add(activity, EX.actorIdentityStatus, Literal('declared-source-label-not-authenticated'))
        add(activity, EX.sourceQueueId, Literal(queue))
        count['activity'] += 1

        changed = queue not in last or last[queue][0] != source['state']
        kind = TOP.StatusChange if changed else TOP.Observation
        entity(outcome, kind, at, source['state'])
        add(outcome, PROV.wasGeneratedBy, activity)  # replaces undefined top:producedBy
        add(outcome, PROV.wasAttributedTo, recorder)
        add(outcome, TOP.recordedAt, Literal(recorded, datatype=XSD.dateTime))
        if changed:
            version(outcome, oseries, at, recorded)
            count['statusChange'] += 1
        else:
            count['observation'] += 1

        entity(evidence, TOP.Log, at, 'recorded')
        version(evidence, series, at, recorded)
        add(evidence, TOP.integrityHash, Literal(row['receiptDigest']['value']))
        add(evidence, TOP.verifiesOutcome, outcome)
        add(evidence, PROV.wasAttributedTo, recorder)
        add(evidence, EX.sourceCoreEntity, URIRef(row['id']))
        add(evidence, EX.sourceCanonicalJSON, Literal(mirror.canonical(source)))
        for node in (activity, outcome, evidence):
            example_timestamps.add_timestamp_fields(g, node, source_ts=at, recorded_at=recorded)
        count['evidence'] += 1

        if queue in last:
            add(activity, TOP.precededBy, last[queue][1])
        last[queue] = (source['state'], activity)

    shapes = Graph().parse(shapes_path, format='turtle')
    conforms, _, txt = validate(g, shacl_graph=shapes, ont_graph=shapes, inference='rdfs', allow_warnings=False)
    out_ttl.parent.mkdir(parents=True, exist_ok=True)
    out_ttl.write_text(g.serialize(format='turtle'))
    out_validation.write_text(txt)
    if not conforms:
        raise RuntimeError(f'TOP Core SHACL validation failed:\n{txt}')

    neg_status = 'skipped'
    if run_negative_control:
        example = next(g.subjects(TOP.integrityHash, None))
        g.remove((example, TOP.validFrom, None))
        bad, _, _ = validate(g, shacl_graph=shapes, ont_graph=shapes, inference='rdfs')
        if bad:
            raise RuntimeError('negative SHACL test unexpectedly passed')
        neg_status = 'missing validFrom rejected'

    return {'coreRows': len(ordered), 'triples': len(g), **count, 'shaclConforms': bool(conforms), 'negativeControl': neg_status}


def main():
    parser = argparse.ArgumentParser(description='Project paginated Core JournalEvents to TOP Core RDF')
    parser.add_argument('--page-size', type=int, default=mirror.DEFAULT_PAGE_SIZE)
    parser.add_argument('--top-dir', default=None)
    args = parser.parse_args()

    top_dir = get_top_dir(args.top_dir)
    rows = mirror.fetch_all_entities('JournalEvent', options='sysAttrs', page_size=args.page_size)
    summary = project_journal_events(
        rows,
        shapes_path=top_dir / 'shapes.ttl',
        out_ttl=top_dir / 'journal-projection.ttl',
        out_validation=top_dir / 'validation.txt',
    )
    print(json.dumps(summary))
    if summary['coreRows'] > 0:
        print('TOP Core SHACL conforms')
        print('negativeControl: ' + summary['negativeControl'])


if __name__ == '__main__':
    main()
