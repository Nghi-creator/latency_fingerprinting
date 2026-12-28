# JSON Schema inventory

The active CLI exports ten current JSON Schemas. Version suffixes describe
individual contracts, not whether an artifact belongs to the historical P0 method.

| Directory | Current contracts |
| --- | --- |
| [measurement/](measurement/) | Metric registry and v2 observation/window |
| [calibration/](calibration/) | Calibration dataset, inspection report and passive run |
| [profiles/](profiles/) | Profile policy and fitted snapshot |
| [profile_matching/](profile_matching/) | Match policy, result and evaluation |

Run `latency-fingerprint export-schemas --output schemas --check` to verify the
current generated schemas against their models. Exporting to another directory
retains these same logical paths.

[measurement/metric-registry-v1.json](measurement/metric-registry-v1.json) is
registry data rather than a JSON Schema; check it separately with
`latency-fingerprint export-metric-registry --output schemas/measurement/metric-registry-v1.json --check`.

Historical P0 and pre-passive generated schemas were retired from the active
tree; recover the appropriate version from the recorded study revision.
See [the historical research archive](../legacy/README.md).
