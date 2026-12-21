"""Keep historical schema pins valid across explicitly reviewed releases."""

_RELEASED_UPDATES = {
    "profile-evaluation-result-v1.schema.json": (
        "18565ae76e0794a12802881a68f71b3c5b4e0ce4953f43330c0f36cd1538f41c",
        "cab70f972936703b024c4dea5f3616acb881bd583d2cca79ef15be46a25eec56",
    ),
    "profile-match-policy-v1.schema.json": (
        "3a10101411ec14aee7e3d3dc0b5bc7df0db934f5a0d9e420346e40af673117a7",
        "2debb82fbb4171e704c05391f9ec39166fbe194083329abb3db34ddf4a4fce19",
    ),
    "profile-match-result-v1.schema.json": (
        "0fb2891b86d31ed6ba951c489a1ce79d9f8f4b121e8c6037d18562f3c9201924",
        "5407ba2048d5f5ad96e008876775a4c94688528a033108220abbf1b053e74620",
    ),
}


def before_metric_role_release(current: dict[str, str]) -> dict[str, str]:
    """Check the released replacement bytes before comparing an earlier inventory pin.

    1278341 extended only these three profile schemas for scoring and diagnostic roles.
    All other file digests must still match the historical inventory exactly.
    """
    historical = current.copy()
    for name, (previous, released) in _RELEASED_UPDATES.items():
        if name in historical:
            assert historical[name] == released, name
            historical[name] = previous
    return historical
