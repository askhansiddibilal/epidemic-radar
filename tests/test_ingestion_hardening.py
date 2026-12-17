"""Regression tests for provider selection and source validation."""

import unittest

from epidemic_radar.ingestion.pipeline import IngestionPipeline
from epidemic_radar.ingestion.policy import (
    SourcePolicyError,
    validate_source_for_ingestion,
)


def source(**changes):
    result = {
        "sourceId": "test-nextstrain",
        "sourceName": "Nextstrain",
        "sourceType": "sequence_metadata",
        "datasetId": "test-dataset",
        "pathogenId": "covid19",
        "url": "https://example.org/data.tsv.xz",
        "dataFormat": "tsv.xz",
        "adapterId": "nextstrain",
        "technicalStatus": "verified",
        "policyStatus": "approved",
        "automaticIngestionEnabled": True,
    }
    result.update(changes)
    return result


class TestSourceValidation(unittest.TestCase):
    def test_accepts_valid_https_source(self):
        validate_source_for_ingestion(source())

    def test_rejects_http(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(source(url="http://example.org/data.tsv"))

    def test_rejects_url_credentials(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(
                source(url="https://user:pass@example.org/data.tsv")
            )

    def test_rejects_url_fragment(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(
                source(url="https://example.org/data.tsv#section")
            )

    def test_rejects_missing_adapter_id(self):
        item = source()
        del item["adapterId"]
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(item)

    def test_rejects_unknown_adapter(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(source(adapterId="unknown"))

    def test_rejects_format_not_supported_by_adapter(self):
        with self.assertRaises(SourcePolicyError):
            validate_source_for_ingestion(source(dataFormat="json"))


class TestProviderAdapterSelection(unittest.TestCase):
    def test_pipeline_selects_adapter_by_adapter_id(self):
        class AlternativeAdapter:
            supported_formats = frozenset({"tsv.xz"})

            def adapt_record(self, row):
                return {"accession": row["record_id"]}

        pipeline = IngestionPipeline({"alternative": AlternativeAdapter()})
        result = pipeline.prepare(
            source=source(adapterId="alternative"),
            source_records=[{"record_id": "ACC-1"}],
        )
        self.assertEqual(result["adapterId"], "alternative")
        self.assertEqual(result["records"][0]["identifiers"]["accession"], "ACC-1")

    def test_reports_individual_rejections(self):
        pipeline = IngestionPipeline()
        result = pipeline.prepare(
            source=source(),
            source_records=[
                {"strain": "valid-sample"},
                "not-a-mapping",
                {"strain": "   "},
            ],
        )
        self.assertEqual(result["recordsSeen"], 3)
        self.assertEqual(result["recordsPrepared"], 1)
        self.assertEqual(result["recordsRejected"], 2)
        self.assertEqual(result["status"], "completed_with_rejections")
        self.assertEqual(result["rejectionCounts"]["TypeError"], 1)
        self.assertEqual(result["rejectionCounts"]["ValueError"], 1)
        self.assertEqual(
            [item["recordIndex"] for item in result["rejections"]],
            [1, 2],
        )

    def test_all_rejected_records_produce_failed_report(self):
        result = IngestionPipeline().prepare(
            source=source(),
            source_records=["invalid", {"strain": " "}],
        )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["recordsPrepared"], 0)
        self.assertEqual(result["recordsRejected"], 2)


if __name__ == "__main__":
    unittest.main()
