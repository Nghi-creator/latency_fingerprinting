"""Unmodified owned fixture with no pressure children."""

ID = "no_injected_fault"


def settings():
    return dict(delay_us=0, pressure_workers=0)


def start_pressure(observer):
    observer.registry()
    return dict(
        workers=0,
        maximum_active_ns=20000000000,
        child_failsafe_ns=40000000000,
        identities=[],
        intent_sha256=None,
        allocation_cores=2,
    )
