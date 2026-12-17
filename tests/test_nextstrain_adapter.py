import unittest
from datetime import UTC, datetime

from epidemic_radar.ingestion.adapters.nextstrain import (
    adapt_nextstrain_record,
)
from epidemic_radar.ingestion.record import build_sequence_record


class TestNextstrainAdapter(unittest.TestCase):
    def test_maps_nextstrain_metadata(self):
        source = {
            "strain": "sample-001",
            "date": "2024-03-15",
            "country": "India",
            "division": "Karnataka",
            "pango_lineage": "JN.1",
            "Nextstrain_clade": "24A",
            "host": "Human",
        }

        adapted = adapt_nextstrain_record(source)

        self.assertNotIn("accession", adapted)
        self.assertEqual(adapted["sourceAccession"], "sample-001")
        self.assertEqual(adapted["COLLECTION_DATE"], "2024-03-15")
        self.assertEqual(adapted["COUNTRY"], "India")
        self.assertEqual(adapted["division"], "Karnataka")
        self.assertEqual(adapted["pango_lineage"], "JN.1")
        self.assertEqual(adapted["clade"], "24A")
        self.assertEqual(adapted["host"], "Human")

    def test_prefers_accession_over_strain(self):
        adapted = adapt_nextstrain_record(
            {
                "accession": "ACC-001",
                "strain": "sample-001",
            }
        )

        self.assertEqual(adapted["accession"], "ACC-001")

    def test_falls_back_to_strain_when_accession_is_missing(self):
        adapted = adapt_nextstrain_record(
            {
                "accession": "?",
                "strain": "sample-001",
            }
        )

        self.assertNotIn("accession", adapted)
        self.assertEqual(adapted["sourceAccession"], "sample-001")

    def test_preserves_original_source_fields(self):
        source = {
            "strain": "sample-001",
            "date": "2024-03-15",
            "country": "India",
            "Nextstrain_clade": "24A",
        }

        adapted = adapt_nextstrain_record(source)

        self.assertEqual(adapted["strain"], "sample-001")
        self.assertEqual(adapted["date"], "2024-03-15")
        self.assertEqual(adapted["country"], "India")
        self.assertEqual(adapted["Nextstrain_clade"], "24A")

    def test_does_not_modify_original_source_record(self):
        source = {
            "strain": "sample-001",
            "date": "2024-03-15",
        }
        original = dict(source)

        adapt_nextstrain_record(source)

        self.assertEqual(source, original)

    def test_skips_missing_metadata(self):
        adapted = adapt_nextstrain_record(
            {
                "strain": "sample-001",
                "date": "unknown",
                "country": "?",
                "pango_lineage": "",
                "Nextstrain_clade": "N/A",
            }
        )

        self.assertNotIn("COLLECTION_DATE", adapted)
        self.assertNotIn("COUNTRY", adapted)
        self.assertNotIn("clade", adapted)

    def test_rejects_non_mapping_input(self):
        for invalid in (None, ["sample-001"], "sample-001"):
            with (
                self.subTest(source_record=invalid),
                self.assertRaisesRegex(TypeError, "must be a mapping"),
            ):
                adapt_nextstrain_record(invalid)

    def test_integrates_with_canonical_record_builder(self):
        source = {
            "strain": "sample-001",
            "date": "2024-03-15",
            "country": "India",
            "division": "Karnataka",
            "pango_lineage": "JN.1",
            "Nextstrain_clade": "24A",
            "host": "Human",
        }

        adapted = adapt_nextstrain_record(source)

        record = build_sequence_record(
            pathogen_id="covid19",
            source_id="nextstrain-covid19-open-metadata",
            source_name="Nextstrain",
            source_url="https://example.org/metadata.tsv",
            ingestion_run_id="integration-test-001",
            source_record=adapted,
            raw_source_record=source,
            retrieved_at=datetime(2024, 5, 1, tzinfo=UTC),
        )

        self.assertEqual(record["pathogenId"], "covid19")
        self.assertIsNone(record["identifiers"]["accession"])
        self.assertEqual(record["identifiers"]["strain"], "sample-001")
        self.assertEqual(
            record["identifiers"]["sourceAccession"],
            "sample-001",
        )
        self.assertEqual(
            record["collection"]["date"],
            "2024-03-15",
        )
        self.assertEqual(record["collection"]["year"], 2024)
        self.assertEqual(record["collection"]["country"], "India")
        self.assertEqual(record["collection"]["division"], "Karnataka")
        self.assertEqual(
            record["classification"],
            {"lineage": "JN.1", "clade": "24A"},
        )
        self.assertEqual(
            record["provenance"]["sourceId"],
            "nextstrain-covid19-open-metadata",
        )
        self.assertEqual(
            record["provenance"]["ingestionRunId"],
            "integration-test-001",
        )
        self.assertEqual(
            record["sourceMetadata"]["rawFields"]["strain"],
            "sample-001",
        )
        self.assertEqual(
            record["sourceMetadata"]["rawFields"]["Nextstrain_clade"],
            "24A",
        )
        self.assertNotIn(
            "accession",
            record["sourceMetadata"]["rawFields"],
        )
        self.assertNotIn(
            "COLLECTION_DATE",
            record["sourceMetadata"]["rawFields"],
        )
        self.assertNotIn(
            "clade",
            record["sourceMetadata"]["rawFields"],
        )

    def test_preserves_strain_without_calling_it_accession(self):
        adapted = adapt_nextstrain_record(
            {
                "strain": "sample-001",
            }
        )

        self.assertEqual(adapted["strain"], "sample-001")
        self.assertNotIn("accession", adapted)
        self.assertEqual(
            adapted["sourceAccession"],
            "sample-001",
        )

    def test_preserves_formal_accession_and_strain_separately(self):
        adapted = adapt_nextstrain_record(
            {
                "accession": "NC-001",
                "strain": "sample-001",
            }
        )

        self.assertEqual(adapted["accession"], "NC-001")
        self.assertEqual(adapted["strain"], "sample-001")
        self.assertEqual(
            adapted["sourceAccession"],
            "NC-001",
        )


if __name__ == "__main__":
    unittest.main()
