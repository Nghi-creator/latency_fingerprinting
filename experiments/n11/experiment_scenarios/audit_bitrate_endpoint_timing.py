"""Match local sender RTP markers to browser frame arrivals; do not score diagnoses."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

WINDOW_MS = 650
MIN_MATCHES = 8


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def match_windows(sender, before, relief):
    """Track a change between monotonic clocks, never an absolute one-way delay."""
    if not sender:
        return None
    origin_ns = min(sender.values())

    def window(rows):
        times = [row["atMs"] for row in rows if number(row.get("atMs"))]
        if not times:
            return None
        end = max(times)
        eligible = [
            row for row in rows if number(row.get("atMs")) and row["atMs"] >= end - WINDOW_MS
        ]
        # Compute one observation per RTP frame, not per render callback or retry.
        matched = {}
        for row in eligible:
            stamp, receive = row.get("rtpTimestamp"), row.get("receiveTimeMs")
            if type(stamp) is not int or stamp not in sender or not number(receive):
                continue
            display = row.get("displayTimeMs")
            matched.setdefault(
                stamp,
                (
                    receive - (sender[stamp] - origin_ns) / 1e6,
                    display - receive if number(display) and display >= receive else None,
                ),
            )
        if len(matched) < MIN_MATCHES:
            return {"matched": len(matched), "callbacks": len(eligible)}
        waits = [wait for _, wait in matched.values() if wait is not None]
        return {
            "matched": len(matched),
            "callbacks": len(eligible),
            "relative_arrival_ms": median(delay for delay, _ in matched.values()),
            "receiver_display_wait_ms": median(waits) if len(waits) >= MIN_MATCHES else None,
        }

    pre, post = window(before), window(relief)

    def reduction(metric):
        if not pre or not post or pre.get(metric) is None or post.get(metric) is None:
            return None
        return round(pre[metric] - post[metric], 2)

    return {
        "before": pre,
        "relief": post,
        "sender_to_receive_reduction_ms": reduction("relative_arrival_ms"),
        "receive_to_display_reduction_ms": reduction("receiver_display_wait_ms"),
    }


def load_sender(path):
    out = {}
    for line in path.read_text().splitlines():
        stamp, send_ns = map(int, line.split())
        if not 0 <= stamp < 2**32 or send_ns <= 0:
            raise ValueError("invalid sender endpoint receipt")
        out[stamp] = min(send_ns, out.get(stamp, send_ns))
    return out


def audit(root):
    results = []
    for case in sorted(root.glob("[0-9]*-*")):
        capture, trace = case / "capture.json", case / "queue.jsonl.sender.tsv"
        if not capture.is_file() or not trace.is_file():
            results.append({"case": case.name, "timing": None})
            continue
        phases = json.loads(capture.read_text())["raw_observation"]["bitrate_phases"]
        relief = phases["relief"]
        results.append(
            {
                "case": case.name,
                "timing": match_windows(
                    load_sender(trace),
                    relief.get("pre_marker_frame_timing") or [],
                    relief.get("video_frame_timing") or [],
                ),
            }
        )
    return {"diagnostic_labels_used": False, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.capture)
    with args.out.open("x") as f:
        json.dump(result, f, indent=2)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
