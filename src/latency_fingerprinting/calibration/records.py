"""Passive run bindings, shared compatibility context and independently reviewed labels."""

from ..json_io import payload_hash


def windows(record, kind):
    if kind != "passive_run":
        raise ValueError("only passive calibration runs are supported")
    return record.windows


def verify_bindings(entry, record, sources):
    binding = entry.source_bindings[0]
    source = sources[binding.source_id]
    artifact = record.windows[0].source_artifact
    if (
        binding.run_id != record.run_id
        or source.run_id != record.run_id
        or source.source_type != artifact.source_type
        or source.source_content_hash != artifact.content_hash
        or source.bundle_schema_version != artifact.bundle_schema_version
    ):
        raise ValueError("passive run source binding mismatch")


def partition_id(record, kind):
    window = windows(record, kind)[0]
    context = window.context.model_dump(mode="json")
    for field in ("context_id", "node_id", "network_scenario"):
        del context[field]
    return (
        "partition-"
        + payload_hash(
            dict(
                input_kind=kind,
                registry=window.registry.model_dump(mode="json"),
                provenance=window.provenance.value,
                capture_method=window.capture_method.model_dump(mode="json"),
                clock=dict(basis=window.clock.basis.value, provenance=window.clock.provenance),
                context=context,
            )
        )[7:]
    )


def semantic_identity(record, kind):
    return kind, payload_hash(record.model_dump(mode="json", by_alias=True))


def label_reasons(entry, reviews):
    review = reviews.get(entry.label_review_id)
    confirmed = review is not None and review.outcome == "confirmed"
    reasons = []
    if entry.label_basis in ("unknown", "declared_only") or not confirmed:
        reasons.append("label_unverified")
    return reasons
