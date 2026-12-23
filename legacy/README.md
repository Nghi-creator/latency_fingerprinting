# Historical research archive

This archive contains research history, not an installed compatibility layer.

- [P0 recorded experiments](experiments/p0/): original controlled runs and evidence.
- [Pre-passive experiments](experiments/pre-passive/): actual N5/N11 recorded studies,
  probe limitations, and historical reproduction procedures.
- [P0 design documents](docs/p0/) and [pre-passive design documents](docs/pre-passive/):
  historical methods, experiment interpretation, and design decisions for the thesis.
- [Historical algorithms](src/latency_fingerprinting/): old analysis, diagnostic
  and experimental implementations retained as method references, not runnable
  packages.

The obsolete synthetic tests, test fixtures, generated schemas, old test-only
documentation and superseded support code have been retired from the working tree.
Their original versions are recoverable from Git commit `ac7d41f5bf14fada42fa8db0b53c6e8651c9eb42` under the
original `legacy/` and `docs/` paths. For faithful historical reproduction,
check out the recorded study's original revision; do not run partial archived
sources against current models. Original recorded experiment data were not changed.

No file here participates in the current passive pipeline or its default test suite.
