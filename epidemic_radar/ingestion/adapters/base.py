"""Shared interface for pathogen metadata source adapters."""

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class MetadataAdapter(Protocol):
    """Contract implemented by source-specific metadata adapters."""

    supported_formats: frozenset[str]

    def adapt_record(
        self,
        source_record: Mapping[str, Any],
    ) -> dict[str, Any]:
        """
        Convert one provider-specific metadata row into standardized fields.

        Implementations must not download data, access databases, or infer
        classifications that are not explicitly supplied by the source.
        """
        ...
