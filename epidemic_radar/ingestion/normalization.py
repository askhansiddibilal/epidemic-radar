"""Source-independent normalization for pathogen surveillance records."""

from collections.abc import Mapping
from typing import Any

CLASSIFICATION_FIELDS = {
    "lineage": ("lineage", "pango_lineage"),
    "clade": ("clade", "Nextstrain_clade"),
    "serotype": ("serotype",),
    "subtype": ("subtype",),
    "genotype": ("genotype",),
}


MISSING_VALUES = {
    "",
    "?",
    "n/a",
    "na",
    "unknown",
    "none",
    "null",
}


def clean_value(value: Any) -> str | None:
    """Return a cleaned string, or None when the value is missing."""

    if value is None:
        return None

    cleaned = str(value).strip()

    if cleaned.lower() in MISSING_VALUES:
        return None

    return cleaned


def normalize_classifications(
    source_record: Mapping[str, Any],
) -> dict[str, str]:
    """
    Extract explicitly supplied pathogen classifications.

    Classification types remain separate. No classification is inferred
    from geography, collection date, pathogen name, or another field.
    """

    normalized: dict[str, str] = {}

    for classification, source_fields in CLASSIFICATION_FIELDS.items():
        for field in source_fields:
            value = clean_value(source_record.get(field))

            if value is not None:
                normalized[classification] = value
                break

    return normalized
