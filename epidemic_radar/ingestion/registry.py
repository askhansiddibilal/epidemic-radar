"""Read registered ingestion sources from MongoDB."""

from collections.abc import Mapping
from typing import Any


class SourceRegistryError(RuntimeError):
    """Raised when a source cannot be resolved from the registry."""


class MongoSourceRegistry:
    """Read-only source registry backed by a MongoDB collection."""

    def __init__(self, collection: Any):
        self.collection = collection

    def get_source(self, source_id: str) -> dict[str, Any]:
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_id must be a non-empty string.")

        source = self.collection.find_one({"sourceId": source_id.strip()})

        if source is None:
            raise SourceRegistryError(f"Source is not registered: {source_id}")

        if not isinstance(source, Mapping):
            raise SourceRegistryError("Registry returned an invalid source document.")

        return dict(source)
