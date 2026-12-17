"""Fail-closed source validation for automated ingestion."""

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit


class SourcePolicyError(PermissionError):
    """Raised when a source is not permitted for automatic ingestion."""


SUPPORTED_ADAPTER_FORMATS = {
    "nextstrain": {"tsv", "tsv.xz"},
}


def validate_source_for_ingestion(
    source: Mapping[str, Any],
    *,
    registered_adapters: Mapping[str, Any] | None = None,
) -> None:
    """Validate source identity, endpoint, adapter, and explicit permissions."""

    if not isinstance(source, Mapping):
        raise TypeError("source must be a mapping.")

    source_id = source.get("sourceId")
    if not isinstance(source_id, str) or not source_id.strip():
        raise SourcePolicyError("Source has no valid sourceId.")

    if source.get("sourceType") != "sequence_metadata":
        raise SourcePolicyError("Only sequence_metadata sources can be ingested.")

    if source.get("technicalStatus") not in {"verified", "available"}:
        raise SourcePolicyError(
            "Source technical status must be verified or available."
        )

    if source.get("policyStatus") != "approved":
        raise SourcePolicyError("Source policy status must be explicitly approved.")

    if source.get("automaticIngestionEnabled") is not True:
        raise SourcePolicyError(
            "Automatic ingestion is not explicitly enabled for this source."
        )

    for field in ("pathogenId", "sourceName", "url", "datasetId", "adapterId"):
        value = source.get(field)
        if not isinstance(value, str) or not value.strip():
            raise SourcePolicyError(f"Source registry field {field} is missing.")

    try:
        parsed = urlsplit(source["url"])
        valid_url = (
            parsed.scheme == "https"
            and bool(parsed.hostname)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except (TypeError, ValueError):
        valid_url = False

    if not valid_url:
        raise SourcePolicyError(
            "Source URL must be HTTPS without credentials or fragment."
        )

    adapter_id = source["adapterId"]

    if registered_adapters is None:
        formats = SUPPORTED_ADAPTER_FORMATS.get(adapter_id)
    else:
        adapter = registered_adapters.get(adapter_id)
        formats = getattr(adapter, "supported_formats", None)

    if not isinstance(formats, (set, frozenset)) or not formats:
        raise SourcePolicyError(
            f"Adapter {adapter_id} has no valid supported_formats declaration."
        )

    if source.get("dataFormat") not in formats:
        raise SourcePolicyError(
            f"Format {source.get('dataFormat')!r} is not supported by {adapter_id}."
        )
