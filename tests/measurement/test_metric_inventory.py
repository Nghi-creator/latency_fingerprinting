"""Keep the reviewed N1 inventory aligned with frozen adapter source contracts."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "tests/data/design_vectors/metric-semantics.md"


def inventory_table(section: str) -> list[dict[str, str]]:
    text = INVENTORY.read_text(encoding="utf-8")
    body = text.split(f"## {section}\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in body.splitlines() if line.startswith("| ")]
    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    return [dict(zip(cells[0], row, strict=True)) for row in cells[2:]]


def test_each_proposed_output_has_one_definition_and_one_mapping() -> None:
    mapping = inventory_table("P0 mapping")
    outputs = inventory_table("Proposed output inventory")
    proposed = [row["proposed v2 feature"] for row in outputs]
    mapped = [name for row in mapping for name in row["proposed v2 feature"].split(", ")]
    assert len(proposed) == len(set(proposed)) == 31
    assert Counter(proposed) == Counter(mapped)
    by_name = {row["proposed v2 feature"]: row for row in outputs}
    for row in mapping:
        for name in row["proposed v2 feature"].split(", "):
            assert by_name[name]["P0 feature"] == row["P0 feature"]
            assert by_name[name]["metric kind"] == row["metric kind"]


def test_raw_fields_exist_in_sanitized_source_and_settings_stay_context() -> None:
    fixture = ROOT / "tests/data/pixelated_bundle/valid-v2"
    headers = {}
    for source, filename in (
        ("browser_webrtc", "stream-telemetry.csv"),
        ("engine_runtime", "engine-telemetry.csv"),
        ("encoder_pipeline", "engine-telemetry.csv"),
    ):
        with (fixture / filename).open(encoding="utf-8", newline="") as file:
            headers[source] = set(next(csv.reader(file)))
    outputs = inventory_table("Proposed output inventory")
    context = {row["raw field"] for row in inventory_table("Context-only fields")}
    assert {"target_fps", "target_bitrate_kbps", "cpu_used", "max_quantizer"} <= context
    for output in outputs:
        assert output["raw field"] in headers[output["source"]]
        assert output["raw field"] not in context
        assert {"captured_at", "elapsed_ms"} <= headers[output["source"]]
