"""Tests for canonical ingestion provenance and reproducibility metadata."""

import unittest
from datetime import UTC, datetime

from epidemic_radar.ingestion.record import build_sequence_record


class TestIngestionProvenance(unittest.TestCase):
    def build(self, **overrides):
        arguments = {
            "pathogen_id": "covid19",
            "source_id": "nextstrain-covid19-open-metadata",
            "source_name": "Nextstrain",
            "source_url": "https://example.org/metadata.tsv",
            "ingestion_run_id": "test-run-001",
            "source_record": {"accession": "sample-001"},
            "retrieved_at": datetime(2024, 5, 1, tzinfo=UTC),
        }
        arguments.update(overrides)
        return build_sequence_record(**arguments)

    def test_includes_versioned_provenance_defaults(self):
        provenance = self.build()["provenance"]

        self.assertEqual(provenance["schemaVersion"], "1.0")
        self.assertIsNone(provenance["datasetId"])
        self.assertIsNone(provenance["datasetVersion"])
        self.assertIsNone(provenance["policyStatusAtIngestion"])
        self.assertEqual(
            provenance["retrieval"],
            {"method": None, "parameters": {}},
        )
        self.assertEqual(
            provenance["selection"],
            {"method": None, "limit": None, "seed": None},
        )

    def test_preserves_supplied_dataset_and_policy_metadata(self):
        provenance = self.build(
            dataset_id="nextstrain-ncov-open-100k",
            dataset_version="release-2026-12",
            policy_status_at_ingestion="not_reviewed",
        )["provenance"]

        self.assertEqual(
            provenance["datasetId"],
            "nextstrain-ncov-open-100k",
        )
        self.assertEqual(
            provenance["datasetVersion"],
            "release-2026-12",
        )
        self.assertEqual(
            provenance["policyStatusAtIngestion"],
            "not_reviewed",
        )

    def test_preserves_retrieval_parameters(self):
        parameters = {
            "format": "tsv.xz",
            "endpoint": "open-metadata",
            "timeoutSeconds": 300,
        }

        provenance = self.build(
            retrieval_method="http_get",
            retrieval_parameters=parameters,
        )["provenance"]

        self.assertEqual(provenance["retrieval"]["method"], "http_get")
        self.assertEqual(provenance["retrieval"]["parameters"], parameters)

    def test_preserves_sampling_method_limit_and_seed(self):
        provenance = self.build(
            selection_method="reservoir",
            selection_limit=5000,
            selection_seed=42,
        )["provenance"]

        self.assertEqual(provenance["selection"]["method"], "reservoir")
        self.assertEqual(provenance["selection"]["limit"], 5000)
        self.assertEqual(provenance["selection"]["seed"], 42)

    def test_does_not_mutate_retrieval_parameters(self):
        parameters = {"format": "tsv"}
        original = dict(parameters)

        self.build(retrieval_parameters=parameters)

        self.assertEqual(parameters, original)

    def test_rejects_invalid_retrieval_parameters(self):
        with self.assertRaisesRegex(TypeError, "must be a mapping"):
            self.build(retrieval_parameters=["invalid"])

    def test_rejects_invalid_selection_limit(self):
        for invalid in (0, -1, True, "500"):
            with (
                self.subTest(selection_limit=invalid),
                self.assertRaisesRegex(ValueError, "positive integer"),
            ):
                self.build(selection_limit=invalid)

    def test_rejects_invalid_selection_seed(self):
        for invalid in (True, "", "   ", 1.5):
            with (
                self.subTest(selection_seed=invalid),
                self.assertRaisesRegex(ValueError, "selection_seed"),
            ):
                self.build(selection_seed=invalid)

    def test_rejects_blank_optional_provenance_text(self):
        for field in (
            "dataset_id",
            "dataset_version",
            "policy_status_at_ingestion",
            "retrieval_method",
            "selection_method",
        ):
            with (
                self.subTest(field=field),
                self.assertRaisesRegex(ValueError, field),
            ):
                self.build(**{field: "   "})


if __name__ == "__main__":
    unittest.main()


class TestRetrievalParametersJsonSafety(unittest.TestCase):
    """Test JSON compatibility and deep-copy behavior."""

    def build_record(self, parameters):
        builder = TestIngestionProvenance("test_includes_versioned_provenance_defaults")
        return builder.build(retrieval_parameters=parameters)

    def test_deeply_copies_nested_parameters(self):
        original = {"filters": {"countries": ["India", "Brazil"]}}
        record = self.build_record(original)
        original["filters"]["countries"].append("Japan")

        self.assertEqual(
            record["provenance"]["retrieval"]["parameters"],
            {"filters": {"countries": ["India", "Brazil"]}},
        )

    def test_rejects_non_string_dictionary_keys(self):
        with self.assertRaisesRegex(TypeError, "keys must be strings"):
            self.build_record({"filters": {1: "invalid"}})

    def test_rejects_non_json_objects(self):
        with self.assertRaisesRegex(TypeError, "unsupported JSON value"):
            self.build_record({"value": object()})

    def test_rejects_non_finite_numbers(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "non-finite"),
            ):
                self.build_record({"value": value})

    def test_rejects_tuples(self):
        with self.assertRaisesRegex(TypeError, "unsupported JSON value"):
            self.build_record({"values": (1, 2, 3)})

    def test_rejects_circular_dictionary(self):
        circular = {}
        circular["self"] = circular
        with self.assertRaisesRegex(ValueError, "circular reference"):
            self.build_record(circular)

    def test_rejects_circular_list(self):
        circular = []
        circular.append(circular)
        with self.assertRaisesRegex(ValueError, "circular reference"):
            self.build_record({"values": circular})
