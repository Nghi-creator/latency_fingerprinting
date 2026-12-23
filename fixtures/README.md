# Regression fixtures

The active passive fingerprinting tests use two fixture families:

- [measurement](measurement/README.md): fixed gauge and counter arithmetic vectors.
- [source-local](source-local/expectations.json): independent source-local measurement expectations.

Raw adapter test inputs are in [tests/data](../tests/data/). Calibration and profile
matching tests construct independent artificial passive runs as needed.

Obsolete synthetic fixtures can be recovered from Git commit `ac7d41f` under `fixtures/`.
They are not part of the current test or runtime path. Do not rewrite frozen evidence merely to make
tests pass.
