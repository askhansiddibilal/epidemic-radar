import unittest
from types import SimpleNamespace

from pymongo.errors import BulkWriteError, NetworkTimeout

from epidemic_radar.ingestion.mongo_store import (
    MongoIngestionStore,
    MongoIngestionWriteError,
)


class FakeCollection:
    def __init__(self):
        self.indexes = []
        self.created_indexes = []
        self.operations = None

    def list_indexes(self):
        return self.indexes

    def create_index(self, keys, **kwargs):
        self.created_indexes.append((keys, kwargs))
        return kwargs.get("name")

    def bulk_write(self, operations, ordered=False):
        self.operations = operations
        return SimpleNamespace(upserted_count=1, modified_count=0)


def sample_record():
    return {
        "sourceRecordId": "stable-record-001",
        "pathogenId": "covid19",
        "identifiers": {
            "accession": "ACCESSION-001",
            "strain": "sample-001",
        },
        "collection": {
            "date": "2025-01-01",
            "year": 2025,
            "country": None,
            "division": "Unknown",
        },
        "classification": {
            "lineage": "XBB.1",
            "clade": None,
        },
        "provenance": {
            "sourceName": "Example source",
            "sourceUrl": "https://example.org/data",
        },
        "quality": {"excluded": False},
    }


class TestMongoStoreHardening(unittest.TestCase):
    def test_sparse_reimport_uses_dotted_updates_and_omits_none_values(self):
        collection = FakeCollection()
        MongoIngestionStore(collection).write_records([sample_record()])

        updates = collection.operations[0]._doc["$set"]

        self.assertEqual(updates["collection.date"], "2025-01-01")
        self.assertEqual(updates["classification.lineage"], "XBB.1")
        self.assertEqual(updates["provenance.sourceName"], "Example source")
        self.assertNotIn("collection.country", updates)
        self.assertNotIn("classification.clade", updates)
        self.assertNotIn("country", updates)
        self.assertNotIn("clade", updates)
        self.assertTrue(all(value is not None for value in updates.values()))

    def test_duplicate_ids_are_rejected_before_database_access(self):
        collection = FakeCollection()
        record = sample_record()

        with self.assertRaisesRegex(ValueError, "Duplicate sourceRecordId"):
            MongoIngestionStore(collection).write_records([record, record.copy()])

        self.assertEqual(collection.created_indexes, [])
        self.assertIsNone(collection.operations)

    def test_blank_identity_is_rejected(self):
        collection = FakeCollection()
        record = sample_record()
        record["sourceRecordId"] = "  "

        with self.assertRaisesRegex(ValueError, "no sourceRecordId"):
            MongoIngestionStore(collection).write_records([record])

        self.assertEqual(collection.created_indexes, [])
        self.assertIsNone(collection.operations)

    def test_bulk_write_error_reports_confirmed_partial_success(self):
        collection = FakeCollection()

        def fail(operations, ordered=False):
            collection.operations = operations
            raise BulkWriteError(
                {
                    "writeErrors": [
                        {"index": 1, "code": 11000, "errmsg": "duplicate key"}
                    ],
                    "nInserted": 1,
                    "nUpserted": 0,
                    "nMatched": 0,
                    "nModified": 0,
                    "nRemoved": 0,
                }
            )

        collection.bulk_write = fail
        first = sample_record()
        second = sample_record()
        second["sourceRecordId"] = "stable-record-002"

        with self.assertRaises(MongoIngestionWriteError) as caught:
            MongoIngestionStore(collection).write_records([first, second])

        result = caught.exception.write_result
        self.assertEqual(result["outcome"], "partial")
        self.assertEqual(result["attempted"], 2)
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertEqual(result["failedOperations"][0]["index"], 1)

    def test_network_failure_marks_write_outcome_unknown(self):
        collection = FakeCollection()

        def fail(operations, ordered=False):
            raise NetworkTimeout("connection lost")

        collection.bulk_write = fail

        with self.assertRaises(MongoIngestionWriteError) as caught:
            MongoIngestionStore(collection).write_records([sample_record()])

        self.assertEqual(caught.exception.write_result["outcome"], "unknown")
        self.assertIsNone(caught.exception.write_result["inserted"])

    def test_valid_unique_batch_is_written_once(self):
        collection = FakeCollection()
        first = sample_record()
        second = sample_record()
        second["sourceRecordId"] = "stable-record-002"

        result = MongoIngestionStore(collection).write_records([first, second])

        self.assertEqual(result, {"processed": 2, "inserted": 1, "modified": 0})
        self.assertEqual(len(collection.operations), 2)


if __name__ == "__main__":
    unittest.main()
