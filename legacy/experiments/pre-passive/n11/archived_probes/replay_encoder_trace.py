"""Frame-aligned VP8 byte trace. Run in the native image, with private I420 on stdin.

Outputs modelled frame arrival delay. No browser, network or RTP observations.
"""

import argparse
import hashlib
import json
import math
import sys
from statistics import median

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gst  # noqa: E402

FPS = 30
FRAME_BYTES = 640 * 480 * 3 // 2
FRAMES = 60
MARKER = 120
RESTORE = 180


def encode(clip, pulse, offset):
    pipeline = Gst.parse_launch(
        "appsrc name=source format=time caps=video/x-raw,format=I420,width=640,height=480,"
        "framerate=30/1 ! vp8enc name=encoder deadline=1 cpu-used=8 threads=1 end-usage=cbr "
        "target-bitrate=1500000 keyframe-max-dist=60 lag-in-frames=0 "
        "! appsink name=encoded sync=false"
    )
    source = pipeline.get_by_name("source")
    sink = pipeline.get_by_name("encoded")
    encoder = pipeline.get_by_name("encoder")
    prior = encoder.get_property("target-bitrate")
    sizes = []
    pipeline.set_state(Gst.State.PLAYING)
    try:
        for index in range(RESTORE + FRAMES):
            if index in (MARKER, RESTORE):
                rate = 500000 if pulse and index == MARKER else prior
                if pulse:
                    encoder.set_property("target-bitrate", rate)
                if encoder.get_property("target-bitrate") != rate:
                    raise RuntimeError("encoder target not acknowledged")
            start = (index + offset) % FRAMES * FRAME_BYTES
            frame = Gst.Buffer.new_wrapped(clip[start : start + FRAME_BYTES])
            frame.pts = index * Gst.SECOND // FPS
            frame.duration = (index + 1) * Gst.SECOND // FPS - frame.pts
            if source.emit("push-buffer", frame) != Gst.FlowReturn.OK:
                raise RuntimeError("encoder rejected frame")
            sample = sink.emit("try-pull-sample", 2 * Gst.SECOND)
            if sample is None or sample.get_buffer().pts != frame.pts:
                raise RuntimeError("missing or misaligned encoded frame")
            sizes.append(sample.get_buffer().get_size())
    finally:
        try:
            if encoder.get_property("target-bitrate") != prior:
                encoder.set_property("target-bitrate", prior)
            if encoder.get_property("target-bitrate") != prior:
                raise RuntimeError("encoder restoration failed")
        finally:
            pipeline.set_state(Gst.State.NULL)
    return sizes


def summarize(sizes, arm, capacity):
    # Simulated FIFO begins empty. A frame contributes its actual compressed size.
    due = 0
    delays = []
    for i, size in enumerate(sizes):
        at = i * 1000 / FPS
        if arm == "queue":
            due = max(at, due) + 8 * size / capacity
            delays.append(50 + due - at)
        else:
            delays.append(145 + 45 * math.sin(2 * math.pi * at / 350))
    before = range(MARKER - 19, MARKER)
    after = range(RESTORE - 19, RESTORE)
    # Frame timestamps in [marker - 650 ms, marker) cover 19 whole frames at 30 fps.
    return {
        "before_bytes": sum(sizes[i] for i in before),
        "late_relief_bytes": sum(sizes[i] for i in after),
        "late_recovery_bytes": sum(sizes[-19:]),
        "pre_marker_backlog_ms": max(0, delays[MARKER - 1] - 50 - 1000 / FPS)
        if arm == "queue"
        else None,
        "offered_cut_pct": 100 * (1 - sum(sizes[i] for i in after) / sum(sizes[i] for i in before)),
        "modelled_arrival_reduction_ms": median(delays[i] for i in before)
        - median(delays[i] for i in after),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offset", required=True, type=int, choices=range(FRAMES))
    parser.add_argument("--capacity", required=True, type=int, choices=range(900, 1801))
    args = parser.parse_args()
    clip = sys.stdin.buffer.read(FRAMES * FRAME_BYTES + 1)
    if len(clip) != FRAMES * FRAME_BYTES:
        parser.error("expected exactly 60 I420 frames")
    Gst.init(None)
    results = {}
    for arm, pulse in (("queue", True), ("variable", True), ("queue", False)):
        sizes = encode(clip, pulse, args.offset)
        results[f"{arm}-{'pulse' if pulse else 'unchanged'}"] = summarize(sizes, arm, args.capacity)
    print(
        json.dumps(
            {
                "source": "offline-vp8-frame-trace",
                "browser_eligible": False,
                "clip_sha256": hashlib.sha256(clip).hexdigest(),
                "encoder_target_bps": [1500000, 500000, 1500000],
                "verified_recovery_frames": FRAMES,
                "offset": args.offset,
                "capacity_kbps": args.capacity,
                "arms": results,
            }
        )
    )


if __name__ == "__main__":
    main()
