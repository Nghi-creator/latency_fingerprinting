"""The owned GStreamer identity element supplies the delay."""

from .clean import start_pressure as start_pressure

ID = "owned_identity_delay"


def settings():
    return dict(delay_us=34000, pressure_workers=0)
