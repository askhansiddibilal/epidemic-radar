"""MongoDB persistence with source-aware identity and legacy-index protection."""

from collections.abc import Iterable, Mapping
from typing import Any

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError, PyMongoError


class MongoIngestionWriteError(RuntimeError):
    """A MongoDB write failed; records the confirmed or uncertain outcome."""

    def __init__(self, message: str, write_result: dict[str, Any]):
        super().__init__(message)
        self.write_result = write_result


class UnsafeDatabaseSchemaError(RuntimeError):
    """Raised when existing indexes make source-aware writes unsafe."""


class MongoIngestionStore:
    """Persist canonical records only when the collection schema is safe."""

    def __init__(self, collection: Any):
        self.collection = collection

    def ensure_safe_indexes(self) -> None:
        """Require sourceRecordId identity and reject the legacy unique index."""
        indexes = list(self.collection.list_indexes())

        for index in indexes:
            keys = dict(index.get("key", {}))
            if (
                index.get("unique") is True
                and "pathogenId" in keys
                and "accession" in keys
            ):
                raise UnsafeDatabaseSchemaError(
                    "Legacy unique index on (pathogenId, accession) must be "
                    "reviewed and migrated before source-aware ingestion."
                )

        self.collection.create_index(
            [("sourceRecordId", 1)],
            unique=True,
            name="unique_source_record_id",
            partialFilterExpression={"sourceRecordId": {"$type": "string"}},
        )

    @staticmethod
    def _to_legacy_compatible_document(record: Mapping[str, Any]) -> dict[str, Any]:
        """Retain fields used by the existing API without inventing accessions."""
        identifiers = record.get("identifiers", {})
        collection = record.get("collection", {})
        provenance = record.get("provenance", {})
        classification = record.get("classification", {})

        document = dict(record)
        document.update(
            {
                "source": provenance.get("sourceName"),
                "sourceUrl": provenance.get("sourceUrl"),
                "date": collection.get("date"),
                "YEAR": collection.get("year"),
                "country": collection.get("country"),
                "division": collection.get("division"),
                "strain": identifiers.get("strain"),
                "accession": identifiers.get("accession"),
                "pango_lineage": classification.get("lineage"),
                "clade": classification.get("clade"),
            }
        )
        return document

    @staticmethod
    def _flatten_non_null(
        value: Mapping[str, Any],
        prefix: str = "",
    ) -> dict[str, Any]:
        """Create dotted MongoDB updates and omit missing values.

        Dotted paths update supplied fields without replacing whole nested
        documents. None values are omitted so sparse re-imports cannot erase
        previously collected metadata.
        """
        flattened: dict[str, Any] = {}

        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else key

            if item is None:
                continue

            if isinstance(item, Mapping):
                flattened.update(MongoIngestionStore._flatten_non_null(item, path))
            else:
                flattened[path] = item

        return flattened

    def write_records(self, records: Iterable[Mapping[str, Any]]) -> dict[str, int]:
        """Upsert by stable sourceRecordId after validating the complete batch."""
        records = list(records)
        if not records:
            return {"processed": 0, "inserted": 0, "modified": 0}

        seen_ids: set[str] = set()

        for index, record in enumerate(records):
            if not isinstance(record, Mapping):
                raise TypeError(f"Record at position {index} must be a mapping.")

            identity = record.get("sourceRecordId")
            if not isinstance(identity, str) or not identity.strip():
                raise ValueError(f"Record at position {index} has no sourceRecordId.")

            if identity in seen_ids:
                raise ValueError(
                    f"Duplicate sourceRecordId in input batch: {identity!r}."
                )
            seen_ids.add(identity)

        self.ensure_safe_indexes()

        operations = []
        for record in records:
            document = self._to_legacy_compatible_document(record)
            update_fields = self._flatten_non_null(document)

            operations.append(
                UpdateOne(
                    {"sourceRecordId": record["sourceRecordId"]},
                    {"$set": update_fields},
                    upsert=True,
                )
            )

        try:
            result = self.collection.bulk_write(operations, ordered=False)
        except BulkWriteError as error:
            details = error.details or {}
            write_errors = details.get("writeErrors", [])
            inserted = int(details.get("nInserted", 0))
            upserted = int(details.get("nUpserted", 0))
            matched = int(details.get("nMatched", 0))
            failed = len(write_errors)
            successful = inserted + upserted + matched

            if details.get("writeConcernErrors"):
                outcome = "unknown"
            elif successful and failed:
                outcome = "partial"
            elif failed and not successful:
                outcome = "failed"
            else:
                outcome = "unknown"

            summary = {
                "outcome": outcome,
                "attempted": len(records),
                "inserted": inserted,
                "upserted": upserted,
                "matched": matched,
                "modified": int(details.get("nModified", 0)),
                "deleted": int(details.get("nRemoved", 0)),
                "failed": failed,
                "failedOperations": [
                    {
                        "index": item.get("index"),
                        "code": item.get("code"),
                        "message": str(item.get("errmsg", ""))[:500],
                    }
                    for item in write_errors[:100]
                ],
                "writeConcernErrors": [
                    {
                        "code": item.get("code"),
                        "message": str(item.get("errmsg", ""))[:500],
                    }
                    for item in details.get("writeConcernErrors", [])[:20]
                ],
            }
            raise MongoIngestionWriteError(
                "MongoDB bulk write failed; partial results were captured.",
                summary,
            ) from error
        except PyMongoError as error:
            summary = {
                "outcome": "unknown",
                "attempted": len(records),
                "inserted": None,
                "upserted": None,
                "matched": None,
                "modified": None,
                "deleted": None,
                "failed": None,
                "failedOperations": [],
                "writeConcernErrors": [],
            }
            raise MongoIngestionWriteError(
                "MongoDB write outcome is unknown; inspect the database before retrying.",
                summary,
            ) from error

        return {
            "processed": len(records),
            "inserted": result.upserted_count,
            "modified": result.modified_count,
        }
