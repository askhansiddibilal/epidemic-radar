"""Adapter for Nextstrain pathogen metadata."""

from collections.abc import Mapping
from typing import Any

from epidemic_radar.ingestion.adapters.base import MetadataAdapter
from epidemic_radar.ingestion.normalization import clean_value


class NextstrainAdapter:
    """Convert Nextstrain metadata rows into standardized fields."""

    supported_formats = frozenset({"tsv", "tsv.xz"})

    def adapt_record(
        self,
        source_record: Mapping[str, Any],
    ) -> dict[str, Any]:
        """
        Convert one Nextstrain metadata row into canonical builder input.

        Formal accessions and strain identifiers remain separate.
        A strain is used as sourceAccession only when no formal accession
        is supplied, to provide a stable source-specific identity.
        """

        if not isinstance(source_record, Mapping):
            raise TypeError("source_record must be a mapping.")

        adapted = dict(source_record)

        accession = clean_value(source_record.get("accession"))
        if accession is None:
            accession = clean_value(source_record.get("ACCESSION"))

        strain = clean_value(source_record.get("strain"))
        source_accession = accession or strain

        if accession is not None:
            adapted["accession"] = accession
        else:
            adapted.pop("accession", None)

        if source_accession is not None:
            adapted["sourceAccession"] = source_accession

        collection_date = clean_value(source_record.get("COLLECTION_DATE"))
        if collection_date is None:
            collection_date = clean_value(source_record.get("date"))

        if collection_date is not None:
            adapted["COLLECTION_DATE"] = collection_date

        country = clean_value(source_record.get("COUNTRY"))
        if country is None:
            country = clean_value(source_record.get("country"))

        if country is not None:
            adapted["COUNTRY"] = country

        division = clean_value(source_record.get("division"))
        if division is not None:
            adapted["division"] = division

        pango_lineage = clean_value(source_record.get("pango_lineage"))
        if pango_lineage is not None:
            adapted["pango_lineage"] = pango_lineage

        nextstrain_clade = clean_value(source_record.get("Nextstrain_clade"))
        if nextstrain_clade is not None:
            adapted["clade"] = nextstrain_clade

        host = clean_value(source_record.get("host"))
        if host is not None:
            adapted["host"] = host

        return adapted


def adapt_nextstrain_record(
    source_record: Mapping[str, Any],
) -> dict[str, Any]:
    """Backward-compatible function interface for Nextstrain adaptation."""

    return NextstrainAdapter().adapt_record(source_record)


def get_nextstrain_adapter() -> MetadataAdapter:
    """Return a Nextstrain adapter through the shared adapter contract."""

    return NextstrainAdapter()
