"""Two workers owned by the fixture's existing pressure supervisor."""

ID = "owned_cpu_pressure"


def settings():
    return dict(delay_us=0, pressure_workers=2)


def start_pressure(observer):
    return observer.pressure.start()
