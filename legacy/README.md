# Maintained P0 compatibility and historical evidence

This directory separates the original P0 implementation and its artifacts from
the current N1–N11 code. P0 still supports the original CLI commands, model import
compatibility, measurement-inspection comparison and historical reproductions.
It is retained compatibility code; these records do not establish current N11
diagnostic performance.

| Directory | Contents |
| --- | --- |
| [src/latency_fingerprinting/p0/](src/latency_fingerprinting/p0/) | Canonical original pipeline, matcher, models, ingestion and synthetic builders |
| [schemas/p0/](schemas/p0/) | Three original generated JSON Schemas |
| [fixtures/p0/](fixtures/p0/) | Deterministic original reference/query vectors |
| [experiments/p0/](experiments/p0/) | Original recorded runs and reproduction procedure |
| [docs/p0/](docs/p0/) | Original contract, model and adapter documentation |
| [tests/](tests/) | P0 regression tests and P0-only example result |

## Imports, installation and commands

The public Python namespace remains `latency_fingerprinting.p0`. A small bridge in
`src/latency_fingerprinting/p0/__init__.py` finds these canonical files in source
and editable checkouts. Wheels include the implementation directly under that
same namespace, with no runtime dependency on this checkout. Public model and
adapter compatibility imports remain available. Shared model primitives, context,
measurement arithmetic and raw-bundle validation stay in the current package.

CLI command names and JSON contracts are unchanged; use the new data paths:

```sh
latency-fingerprint validate legacy/fixtures/p0/query_cases/similar_network/observation.json
latency-fingerprint match \
  legacy/fixtures/p0/query_cases/similar_network/observation.json \
  --fingerprints legacy/fixtures/p0/reference_cases
python legacy/experiments/p0/controlled-run-001/record_seed_fingerprint.py --check
```

The complete test suite includes `legacy/tests/` automatically. To run only that
compatibility suite, use `python -m pytest legacy/tests`. Historical JSON/schema
and fixture bytes are preserved; relocation does not regenerate scientific data.

## Schema exports and historical sources

`export-schemas --output schemas --check` checks the checkout's split inventory:
39 current schemas here in the main `schemas/` tree and three under
`legacy/schemas/p0/`. Export to a separate directory still writes all 42 schemas,
including the original `p0/` logical keys, so existing portable consumers work.
No other `v1` family is classified as P0 merely because of its version suffix.

Previously frozen experiments retain their original source paths, hashes and
archived snapshots. Use their recorded revision/source for replay; this layout
change does not rewrite those snapshots or qualify a new research source.
