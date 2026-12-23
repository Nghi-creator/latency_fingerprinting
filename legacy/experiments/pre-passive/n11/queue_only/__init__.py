"""Engineering evidence gate for an owned N11 SRTP queue."""


def verify_phase(arm, port, start, end):
    for row in (start, end):
        if row["port"] != port or not row["pair"]:
            raise ValueError("unverified selected endpoint")
        if any(
            type(row[k]) is not int or row[k] < 0
            for k in ("ssrc", "changes", "offered", "sent", "drops", "depth", "received")
        ):
            raise ValueError("invalid counters")
        if row["offered"] != row["sent"] + row["drops"] + row["depth"]:
            raise ValueError("queue accounting mismatch")
    if any(start[k] != end[k] for k in ("pair", "changes", "ssrc")):
        raise ValueError("selected media path changed")
    if any(end[k] <= start[k] for k in ("received", "offered", "sent")):
        raise ValueError("no media progress")
    drops = end["drops"] - start["drops"]
    if not ((arm == "overflow" and drops > 0) or (arm == "clean" and drops == 0)):
        raise ValueError("unverified queue dose")
    return drops
