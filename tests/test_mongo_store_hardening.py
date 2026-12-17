import unittest
from types import SimpleNamespace

from epidemic_radar.ingestion.mongo_store import MongoIngestionStore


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
