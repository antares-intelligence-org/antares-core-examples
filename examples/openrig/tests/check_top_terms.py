#!/usr/bin/env python3
"""Check the TOP terms used by the example projections.

1. Every top: IRI written by the projection code (TOP.<term> in the projectors and
   T.<term> in the store) must be declared in the pinned TOP shapes file.
2. With --graph, every top: IRI that appears in a generated projection graph must
   be declared in the pinned TOP shapes file.
Exit 0 when all terms are declared, 1 otherwise.
"""
import argparse, pathlib, re, sys

HERE = pathlib.Path(__file__).resolve().parent
CJ = HERE.parent / 'vendor' / 'core-journal'
TOP = 'https://top.scientix.ai/v1#'
CODE = ['top_project.py', 'top_telemetry_project.py', 'top_store.py']


def declared_terms(shapes):
    text = shapes.read_text()
    return set(re.findall(r'\btop:([A-Za-z][A-Za-z0-9_]*)', text))


def code_terms():
    used = {}
    for name in CODE:
        for m in re.finditer(r'\b(?:TOP|T)\.([A-Za-z][A-Za-z0-9_]*)', (CJ / name).read_text()):
            used.setdefault(m.group(1), set()).add(name)
    return used


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--graph', action='append', default=[], help='projection Turtle file to check')
    args = ap.parse_args()
    declared = declared_terms(CJ / 'top' / 'shapes.ttl')
    bad = 0
    used = code_terms()
    for term in sorted(used):
        ok = term in declared
        print(f"{'ok' if ok else 'UNDECLARED'}: top:{term} used in {', '.join(sorted(used[term]))}")
        bad += 0 if ok else 1
    if args.graph:
        from rdflib import Graph
        for path in args.graph:
            g = Graph().parse(path, format='turtle')
            terms = set()
            for triple in g:
                for node in triple:
                    s = str(node)
                    if s.startswith(TOP):
                        terms.add(s[len(TOP):])
            for term in sorted(terms):
                ok = term in declared
                print(f"{'ok' if ok else 'UNDECLARED'}: top:{term} in {path}")
                bad += 0 if ok else 1
    print(f"top term check: {bad} undeclared term(s)")
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
