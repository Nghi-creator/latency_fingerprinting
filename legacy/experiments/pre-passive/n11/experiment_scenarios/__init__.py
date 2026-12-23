"""Closed original N11 controls. Queue experiments use a separate protocol."""

from . import clean, cpu_pressure, identity_delay

_SCENARIOS = {module.ID: module for module in (clean, identity_delay, cpu_pressure)}
CONDITIONS = tuple(_SCENARIOS)


def scenario(condition):
    if type(condition) is not str or condition not in _SCENARIOS:
        raise ValueError("closed condition required")
    return _SCENARIOS[condition]


def condition_variant(condition):
    return scenario(condition).settings()
