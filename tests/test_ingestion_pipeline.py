"""Tests for registry policy, orchestration, and safe persistence."""

import unittest
from datetime import UTC, datetime

from epidemic_radar.ingestion.mongo_store import (
    MongoIngestionStore,
    UnsafeDatabaseSchemaError,
)
from epidemic_radar.ingestion.pipeline import IngestionError, IngestionPipeline
from epidemic_radar.ingestion.policy import (
    SourcePolicyError,
    validate_source_for_ingestion,
)
from epidemic_radar.ingestion.registry import (
    MongoSourceRegistry,
    SourceRegistryError,
)


def approved_source(**overrides):
    source = {
        "sourceId": "test-nextstrain-covid",
        "sourceName": "Nextstrain",
        "sourceType": "sequence_metadata",
        "datasetId": "test-dataset",
        "pathogenId": "covid19",
        "url": "https://example.org/metadata.tsv.xz",
        "dataFormat": "tsv.xz",
        "adapterId": "nextstrain",
        "technicalStatus": "verified",
        "policyStatus": "approved",
        "automaticIngestionEnabled": True,
    }
    source.update(overrides)
    return source


class FakeRegistryCollection:
    def __init__(self, document):
        self.document = document

    def find_one(self, query):
        if self.document and self.document.get("sourceId") == query["sourceId"]:
            return self.document
        return None


class FakeWriter:
    def __init__(self):
        self.calls = []

    def write_records(self, records):
        self.calls.append(list(records))


class FakeWriteResult:
    upserted_count = 1
    modified_count = 2


class FakeMongoCollection:
    def __init__(self, indexes=None):
        self.indexes = indexes or [{"name": "_id_", "key": {"_id": 1}}]
        self.created_indexes = []
        self.operations = None

    def list_indexes(self):
        return self.indexes

    def create_index(self, keys, **kwargs):
        self.created_indexes.append((keys, kwargs))
        return kwargs.get("name")

    def bulk_write(self, operations, ordered=False):
        self.operations = operations
        return FakeWriteResult()


class TestSourceRegistry(unittest.TestCase):
    def test_reads_registered_source(self):
        source = approved_source()
        registry = MongoSourceRegistry(FakeRegistryCollection(source))
        self.assertEqual(registry.get_source(source["sourceId"]), source)

    def test_rejects_unknown_source(self):
        registry = MongoSourceRegistry(FakeRegistryCollection(None))
        with self.assertRaises(SourceRegistryError):
            registry.get_source("missing")

    def test_rejects_blank_source_id(self):
        registry = MongoSourceRegistry(FakeRegistryCollection(None))
        with self.assertRaises(ValueError):
            registry.get_source(" ")


class TestSourcePolicy(unittest.TestCase):
    def test_accepts_explicitly_approved_source(self):
        validate_source_for_ingestion(approved_source())

    def test_blocks_unreviewed_source(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(approved_source(policyStatus="not_reviewed"))

    def test_blocks_automatic_ingestion_disabled(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(
                approved_source(automaticIngestionEnabled=False)
            )

    def test_blocks_unverified_technical_status(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(
                approved_source(technicalStatus="previously_ingested")
            )

    def test_blocks_wrong_source_type(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(approved_source(sourceType="outbreak_news"))

    def test_blocks_unsupported_format(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(approved_source(dataFormat="json"))

    def test_requires_real_boolean_true(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(approved_source(automaticIngestionEnabled=1))


class TestIngestionPipeline(unittest.TestCase):
    def setUp(self):
        self.pipeline = IngestionPipeline()
        self.source = approved_source()
        self.rows = [
            {
                "strain": "sample-001",
                "date": "2024-03-12",
                "country": "India",
                "pango_lineage": "XBB.1",
                "Nextstrain_clade": "24A",
            },
            {
                "accession": "ACC-002",
                "strain": "sample-002",
                "date": "2024",
                "country": "Brazil",
            },
        ]

    def test_dry_run_prepares_records_without_writer(self):
        result = self.pipeline.prepare(
            source=self.source,
            source_records=self.rows,
            dry_run=True,
            run_id="run-test",
            retrieved_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        self.assertEqual(result["status"], "dry_run")
        self.assertEqual(result["recordsPrepared"], 2)
        self.assertEqual(result["records"][0]["identifiers"]["accession"], None)
        self.assertEqual(
            result["records"][0]["identifiers"]["sourceAccession"],
            "sample-001",
        )
        self.assertEqual(
            result["records"][1]["identifiers"]["accession"],
            "ACC-002",
        )

    def test_preserves_raw_source_fields(self):
        result = self.pipeline.prepare(
            source=self.source,
            source_records=self.rows[:1],
        )
        self.assertEqual(
            result["records"][0]["sourceMetadata"]["rawFields"],
            self.rows[0],
        )

    def test_records_share_run_timestamp(self):
        timestamp = datetime(2026, 1, 1, tzinfo=UTC)
        result = self.pipeline.prepare(
            source=self.source,
            source_records=self.rows,
            retrieved_at=timestamp,
        )
        self.assertTrue(
            all(
                record["provenance"]["retrievedAt"] == timestamp
                for record in result["records"]
            )
        )

    def test_policy_is_checked_before_processing(self):
        with self.assertRaises(SourcePolicyError):
            self.pipeline.prepare(
                source=approved_source(policyStatus="not_reviewed"),
                source_records=self.rows,
            )

    def test_invalid_row_is_reported_before_writer_receives_valid_records(self):
        writer = FakeWriter()
        result = self.pipeline.prepare(
            source=self.source,
            source_records=[self.rows[0], "invalid"],
            dry_run=False,
            writer=writer,
        )
        self.assertEqual(result["recordsRejected"], 1)
        self.assertEqual(result["recordsPrepared"], 1)
        self.assertEqual(len(writer.calls), 0)
        self.assertIsNone(result["writeResult"])
        self.assertIsNotNone(result["writeSkippedReason"])

    def test_explicitly_allows_partial_ingestion(self):
        writer = FakeWriter()
        result = self.pipeline.prepare(
            source=self.source,
            source_records=[self.rows[0], "invalid"],
            dry_run=False,
            writer=writer,
            allow_partial=True,
        )
        self.assertEqual(result["recordsRejected"], 1)
        self.assertEqual(len(writer.calls), 1)
        self.assertEqual(len(writer.calls[0]), 1)
        self.assertIsNone(result["writeSkippedReason"])

    def test_rejects_non_boolean_partial_permission(self):
        with self.assertRaises(TypeError):
            self.pipeline.prepare(
                source=self.source,
                source_records=self.rows,
                allow_partial=1,
            )

    def test_non_dry_run_requires_writer(self):
        with self.assertRaises(IngestionError):
            self.pipeline.prepare(
                source=self.source,
                source_records=self.rows,
                dry_run=False,
            )

    def test_non_dry_run_calls_writer_once(self):
        writer = FakeWriter()
        result = self.pipeline.prepare(
            source=self.source,
            source_records=self.rows,
            dry_run=False,
            writer=writer,
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(len(writer.calls), 1)
        self.assertEqual(len(writer.calls[0]), 2)

    def test_empty_input_is_valid_dry_run(self):
        result = self.pipeline.prepare(
            source=self.source,
            source_records=[],
        )
        self.assertEqual(result["recordsPrepared"], 0)

    def test_passes_selection_metadata_to_provenance(self):
        result = self.pipeline.prepare(
            source=self.source,
            source_records=self.rows[:1],
            selection_method="reservoir",
            selection_limit=100,
            selection_seed=42,
        )
        selection = result["records"][0]["provenance"]["selection"]
        self.assertEqual(selection["method"], "reservoir")
        self.assertEqual(selection["limit"], 100)
        self.assertEqual(selection["seed"], 42)


class TestMongoIngestionStore(unittest.TestCase):
    def setUp(self):
        self.record = {
            "sourceRecordId": "abc123",
            "pathogenId": "covid19",
            "identifiers": {
                "accession": None,
                "strain": "sample-001",
                "sourceAccession": "sample-001",
            },
            "collection": {
                "date": "2024-03-12",
                "year": 2024,
                "country": "India",
                "division": None,
            },
            "classification": {"lineage": "XBB.1", "clade": "24A"},
            "provenance": {
                "sourceName": "Nextstrain",
                "sourceUrl": "https://example.org/data",
            },
        }

    def test_creates_partial_unique_source_identity_index(self):
        collection = FakeMongoCollection()
        store = MongoIngestionStore(collection)
        store.ensure_safe_indexes()
        self.assertEqual(
            collection.created_indexes[0][1]["name"],
            "unique_source_record_id",
        )
        self.assertEqual(
            collection.created_indexes[0][1]["partialFilterExpression"],
            {"sourceRecordId": {"$type": "string"}},
        )

    def test_blocks_legacy_unique_accession_index(self):
        collection = FakeMongoCollection(
            [
                {
                    "name": "unique_pathogen_accession",
                    "key": {"pathogenId": 1, "accession": 1},
                    "unique": True,
                }
            ]
        )
        store = MongoIngestionStore(collection)
        with self.assertRaises(UnsafeDatabaseSchemaError):
            store.write_records([self.record])
        self.assertIsNone(collection.operations)

    def test_upserts_by_source_record_id(self):
        collection = FakeMongoCollection()
        store = MongoIngestionStore(collection)
        result = store.write_records([self.record])
        self.assertEqual(result["processed"], 1)
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(
            collection.operations[0]._filter,
            {"sourceRecordId": "abc123"},
        )

    def test_does_not_promote_strain_to_accession(self):
        document = MongoIngestionStore._to_legacy_compatible_document(self.record)
        self.assertIsNone(document["accession"])
        self.assertEqual(document["strain"], "sample-001")

    def test_preserves_legacy_api_fields(self):
        document = MongoIngestionStore._to_legacy_compatible_document(self.record)
        self.assertEqual(document["source"], "Nextstrain")
        self.assertEqual(document["YEAR"], 2024)
        self.assertEqual(document["country"], "India")
        self.assertEqual(document["pango_lineage"], "XBB.1")
        self.assertEqual(document["clade"], "24A")

    def test_rejects_record_without_source_identity(self):
        store = MongoIngestionStore(FakeMongoCollection())
        with self.assertRaises(ValueError):
            store.write_records([{"pathogenId": "covid19"}])

    def test_empty_write_does_not_touch_database(self):
        collection = FakeMongoCollection()
        result = MongoIngestionStore(collection).write_records([])
        self.assertEqual(result["processed"], 0)
        self.assertEqual(collection.created_indexes, [])


if __name__ == "__main__":
    unittest.main()
