#!/usr/bin/env python3
"""Persist typed TOP projection to Core via NGSI-LD entities; read back and validate.
For scalar literals the pinned RDF mapping supplies the datatype; Core is not a triplestore.
Create-only enforcement lives at the loopback admission boundary (admission_proxy.py),
not Core native storage. No source data outside synthetic pilot.
"""
import json, os, pathlib, sys, urllib.parse
from rdflib import Graph, Literal, Namespace, RDF, URIRef, XSD
from pyshacl import validate
import mirror

P = pathlib.Path(__file__).resolve().parent
T = Namespace('https://top.scientix.ai/v1#')
EX = Namespace('https://example.org/openrig-pilot#')
# Example boolean fields are stored as the strings 'true' or 'false'; restore xsd:boolean on readback.
BOOLS = {
    str(EX.sourceTimeTruncated),
    str(EX.sourceTimezoneAssumed),
}
DATES = {
    str(T.observedAt),
    str(T.recordedAt),
    str(T.startTime),
    str(T.endTime),
    str(T.validFrom),
    str(T.validUntil),
}


def get_top_dir():
    override = os.environ.get('PILOT_TOP_DIR')
    return pathlib.Path(override) if override else (P / 'top')


def main():
    top_dir = get_top_dir()
    ttl_name = sys.argv[1] if len(sys.argv) > 1 else 'journal-projection.ttl'
    base = mirror.resolve_base()
    g = Graph().parse(top_dir / ttl_name, format='turtle')
    r = Graph()
    counts = {'created': 0, 'unchanged': 0, 'verified': 0}

    for s in sorted(set(g.subjects(RDF.type, None)), key=str):
        types = sorted(str(t) for t in g.objects(s, RDF.type))
        d = {'id': str(s), 'type': types[0] if len(types) == 1 else types}
        for pred in set(g.predicates(s, None)) - {RDF.type}:
            vals = list(g.objects(s, pred))
            if len(vals) != 1:
                raise RuntimeError(f'expected single object for {(s, pred)}, got {len(vals)}')
            val = vals[0]
            if isinstance(val, URIRef):
                d[str(pred)] = {'type': 'Relationship', 'object': str(val)}
            else:
                d[str(pred)] = {'type': 'Property', 'value': str(val)}
        code, raw = mirror.call('POST', base, d)
        if code == 201:
            counts['created'] += 1
        elif code == 409:
            counts['unchanged'] += 1
        else:
            raise RuntimeError(f'POST {code}: {raw[:300]} {d["id"]}')
        code, raw = mirror.call('GET', base + '/' + urllib.parse.quote(str(s), safe=''))
        if code != 200:
            raise RuntimeError(f'GET readback failed: {code}')
        out, _ = mirror.strict_json_loads(raw)
        observed = out['type'] if isinstance(out['type'], list) else [out['type']]
        if sorted(observed) != types:
            raise RuntimeError(f'type mismatch: {observed} != {types}')
        for t in observed:
            r.add((s, RDF.type, URIRef(t)))
        for pred, attr in d.items():
            if pred in ('id', 'type'):
                continue
            actual = out[pred]
            if not all(actual.get(k) == v for k, v in attr.items()):
                raise RuntimeError(f'attribute mismatch on {pred}: {actual} != {attr}')
            val = actual.get('object') if attr['type'] == 'Relationship' else actual.get('value')
            if attr['type'] == 'Relationship':
                o = URIRef(val)
            else:
                dt = (
                    XSD.anyURI if pred == str(T.identifier)
                    else XSD.dateTime if pred in DATES
                    else XSD.string if pred == str(T.status)
                    else XSD.boolean if pred in BOOLS
                    else None
                )
                o = Literal(val, datatype=dt)
            r.add((s, URIRef(pred), o))
        counts['verified'] += 1

    shapes = Graph().parse(top_dir / 'shapes.ttl', format='turtle')
    conforms, _, txt = validate(r, shacl_graph=shapes, ont_graph=shapes, inference='rdfs')
    if not conforms:
        raise RuntimeError(f'readback SHACL validation failed:\n{txt}')
    print(json.dumps({**counts, 'triples': len(r), 'readbackShaclConforms': bool(conforms)}))
    (top_dir / ('readback-' + ttl_name)).write_text(r.serialize(format='turtle'))


if __name__ == '__main__':
    main()
