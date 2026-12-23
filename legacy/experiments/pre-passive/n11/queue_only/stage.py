"""Apply queue-only extensions to an isolated producer tree."""

import shutil
from pathlib import Path

from experiments.n11.experiment_scenarios.queue_overflow import RELAY
from experiments.n11.producer_copy import copy_producer, patch

HERE = Path(__file__).resolve().parent


def stage(root):
    research = copy_producer(root)
    runtime = Path("engine/runtime")
    patch(
        root / runtime / "research/live_probe_control/peers/peer_worker.py",
        "keyframe-max-dist=120",
        "keyframe-max-dist=12",
    )
    shutil.copy(RELAY, research / "n11/relay.cjs")
    for name in ("bridge.mjs", "capture.mjs"):
        shutil.copy(HERE / name, research / "n11")
    browser = research / "n10/browser"
    page = browser / "nativeBrowserPage.mjs"
    patch(page, "scope.localIce.add(candidate.toJSON())", "void 0")
    patch(
        page,
        "await scope.pc.setRemoteDescription(answer)",
        "if(/^a=candidate:/m.test(answer.sdp))throw Error('embedded candidate');"
        "await scope.pc.setRemoteDescription(answer)",
    )
    patch(
        page,
        "scope.remoteCandidates++;",
        "const line=await window.queueCandidate(candidate.candidate);if(!line)return;"
        "candidate={...candidate,candidate:line};scope.remoteCandidates++;",
    )
    patch(page, "window.iceStartup =", (HERE / "receiver.js").read_text() + "\nwindow.iceStartup =")
    host = browser / "nativeBrowserAcceptance.mjs"
    patch(host, "import assert", "import {bridge} from '../../n11/bridge.mjs';\nimport assert")
    patch(host, '"127.0.0.1::8080"', '"127.0.0.1::8080","--publish","127.0.0.1::49876/udp"')
    patch(
        host,
        "const pageErrors = [];",
        "const checkpoint=await bridge(first,name,docker,command,options);const pageErrors = [];",
    )
    patch(
        host,
        "const raw=await first.evaluate(phase=>globalThis.collectPairedPhase(phase),phase.phase);",
        "await checkpoint(phase.phase,'start');"
        "const raw=await first.evaluate(phase=>globalThis.collectPairedPhase(phase),phase.phase);"
        "await checkpoint(phase.phase,'end');",
    )
    patch(host, '"engineering_no_fault_no_label"', '"queue_engineering"', 2)
    patch(host, '"n11-contained-paired-observation-v1"', '"queue-paired-v1"', 2)
    patch(
        research / "n11/receipts/pairedObservationReceipt.mjs",
        "engineering_control_only_no_fault_no_label",
        "engineering_queue_control_no_label",
    )
    patch(
        research / "n11/export/rawObservationExport.mjs",
        "contained-native-paired-source-local-v1",
        "contained-queue-paired-v1",
    )
    return research / "n11/capture.mjs"
