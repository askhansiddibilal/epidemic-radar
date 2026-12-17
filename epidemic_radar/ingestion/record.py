"""Canonical internal representation of pathogen sequence metadata."""

import hashlib
import json
import math
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from epidemic_radar.ingestion.normalization import (
    clean_value,
    normalize_classifications,
)


def _first_valid(*values: Any) -> str | None:
    """Return the first non-missing value from candidate fields."""

    for value in values:
        cleaned = clean_value(value)
        if cleaned is not None:
            return cleaned

    return None


def _parse_collection_date(
    value: str | None,
) -> tuple[str | None, int | None]:
    """Validate supported collection-date formats and return date and year."""

    if value is None:
        return None, None

    if re.fullmatch(r"[0-9]{4}", value):
        year = int(value)
        return (value, year) if 1900 <= year <= 2100 else (None, None)

    if re.fullmatch(r"[0-9]{4}-[0-9]{2}", value):
        year = int(value[:4])
        month = int(value[5:7])

        if 1900 <= year <= 2100 and 1 <= month <= 12:
            return value, year

        return None, None

    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        try:
            parsed_date = datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError:
            return None, None

        if 1900 <= parsed_date.year <= 2100 and value == parsed_date.isoformat():
            return value, parsed_date.year

    return None, None


def _copy_json_value(
    value: Any,
    path: str = "retrieval_parameters",
    active_ids: set[int] | None = None,
) -> Any:
    """Validate and deeply copy JSON-compatible provenance values."""
    if active_ids is None:
        active_ids = set()

    if value is None or isinstance(value, (str, bool, int)):
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must not contain non-finite numbers.")
        return value

    if isinstance(value, (list, dict)):
        identity = id(value)
        if identity in active_ids:
            raise ValueError(f"{path} contains a circular reference.")

        active_ids.add(identity)
        try:
            if isinstance(value, list):
                return [
                    _copy_json_value(item, f"{path}[{index}]", active_ids)
                    for index, item in enumerate(value)
                ]

            copied = {}
            for key, item in value.items():
                if not isinstance(key, str):
                    raise TypeError(f"{path} dictionary keys must be strings.")
                copied[key] = _copy_json_value(item, f"{path}.{key}", active_ids)
            return copied
        finally:
            active_ids.remove(identity)

    raise TypeError(f"{path} contains unsupported JSON value: {type(value).__name__}.")


def _build_source_record_id(
    pathogen_id: str,
    source_id: str,
    source_accession: str,
) -> str:
    """Build a stable identity for one record from one registered source."""

    identity_components = [
        pathogen_id.strip(),
        source_id.strip(),
        source_accession,
    ]

    identity_payload = json.dumps(
        identity_components,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")

    return hashlib.sha256(identity_payload).hexdigest()


def build_sequence_record(
    *,
    pathogen_id: str,
    source_id: str,
    source_name: str,
    source_url: str,
    ingestion_run_id: str,
    source_record: Mapping[str, Any],
    raw_source_record: Mapping[str, Any] | None = None,
    retrieved_at: datetime | None = None,
    dataset_id: str | None = None,
    dataset_version: str | None = None,
    policy_status_at_ingestion: str | None = None,
    retrieval_method: str | None = None,
    retrieval_parameters: Mapping[str, Any] | None = None,
    selection_method: str | None = None,
    selection_limit: int | None = None,
    selection_seed: int | str | None = None,
) -> dict[str, Any]:
    """
    Build a canonical sequence metadata record.

    Required identity and provenance fields must be supplied explicitly.
    Classification values are extracted only from source-provided fields.
    Original source fields are retained for traceability.
    """

    if not isinstance(source_record, Mapping):
        raise TypeError("source_record must be a mapping.")

    if raw_source_record is not None and not isinstance(raw_source_record, Mapping):
        raise TypeError("raw_source_record must be a mapping.")

    required_values = {
        "pathogen_id": pathogen_id,
        "source_id": source_id,
        "source_name": source_name,
        "source_url": source_url,
        "ingestion_run_id": ingestion_run_id,
    }

    for field, value in required_values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string.")

    accession = _first_valid(
        source_record.get("accession"),
        source_record.get("ACCESSION"),
    )

    strain = _first_valid(source_record.get("strain"))

    source_accession = _first_valid(
        source_record.get("sourceAccession"),
        accession,
    )

    if source_accession is None:
        raise ValueError(
            "Source record must contain a valid sourceAccession or accession."
        )

    source_record_id = _build_source_record_id(
        pathogen_id,
        source_id,
        source_accession,
    )

    collection_date = _first_valid(
        source_record.get("COLLECTION_DATE"),
        source_record.get("collection_date"),
        source_record.get("date"),
    )

    country = _first_valid(
        source_record.get("COUNTRY"),
        source_record.get("country"),
    )

    division = clean_value(source_record.get("division"))

    host = clean_value(source_record.get("host"))

    collection_date, year = _parse_collection_date(collection_date)

    optional_text_values = {
        "dataset_id": dataset_id,
        "dataset_version": dataset_version,
        "policy_status_at_ingestion": policy_status_at_ingestion,
        "retrieval_method": retrieval_method,
        "selection_method": selection_method,
    }

    for field, value in optional_text_values.items():
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f"{field} must be None or a non-empty string.")

    if retrieval_parameters is not None and not isinstance(
        retrieval_parameters, Mapping
    ):
        raise TypeError("retrieval_parameters must be a mapping.")

    if selection_limit is not None and (
        isinstance(selection_limit, bool)
        or not isinstance(selection_limit, int)
        or selection_limit <= 0
    ):
        raise ValueError("selection_limit must be a positive integer or None.")

    if selection_seed is not None and (
        isinstance(selection_seed, bool)
        or not isinstance(selection_seed, (int, str))
        or (isinstance(selection_seed, str) and not selection_seed.strip())
    ):
        raise ValueError(
            "selection_seed must be an integer, non-empty string, or None."
        )

    timestamp = retrieved_at or datetime.now(UTC)

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("retrieved_at must be timezone-aware.")

    return {
        "pathogenId": pathogen_id.strip(),
        "sourceRecordId": source_record_id,
        "host": host,
        "identifiers": {
            "accession": accession,
            "strain": strain,
            "sourceAccession": source_accession,
        },
        "collection": {
            "date": collection_date,
            "year": year,
            "country": country,
            "division": division,
        },
        "classification": normalize_classifications(source_record),
        "provenance": {
            "schemaVersion": "1.0",
            "sourceId": source_id.strip(),
            "sourceName": source_name.strip(),
            "sourceUrl": source_url.strip(),
            "datasetId": clean_value(dataset_id),
            "datasetVersion": clean_value(dataset_version),
            "ingestionRunId": ingestion_run_id.strip(),
            "retrievedAt": timestamp,
            "policyStatusAtIngestion": clean_value(policy_status_at_ingestion),
            "retrieval": {
                "method": clean_value(retrieval_method),
                "parameters": _copy_json_value(dict(retrieval_parameters or {})),
            },
            "selection": {
                "method": clean_value(selection_method),
                "limit": selection_limit,
                "seed": selection_seed,
            },
        },
        "quality": {
            "excluded": False,
        },
        "sourceMetadata": {
            "rawFields": dict(
                source_record if raw_source_record is None else raw_source_record
            ),
        },
    }
