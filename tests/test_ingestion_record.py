import unittest
from datetime import UTC, datetime

from epidemic_radar.ingestion.record import build_sequence_record


class TestBuildSequenceRecord(unittest.TestCase):
    def build(self, source_record, **overrides):
        arguments = {
            "pathogen_id": "covid19",
            "source_id": "nextstrain-covid19-open-metadata",
            "source_name": "Nextstrain",
            "source_url": "https://example.org/metadata.tsv",
            "ingestion_run_id": "test-run-001",
            "source_record": source_record,
            "retrieved_at": datetime(2024, 5, 1, tzinfo=UTC),
        }
        arguments.update(overrides)
        return build_sequence_record(**arguments)

    def test_builds_complete_record(self):
        record = self.build(
            {
                "strain": "sample-001",
                "sourceAccession": "sample-001",
                "date": "2024-03-15",
                "country": "India",
                "division": "Karnataka",
                "pango_lineage": "JN.1",
                "Nextstrain_clade": "24A",
            }
        )

        self.assertEqual(record["pathogenId"], "covid19")
        self.assertIsNone(record["identifiers"]["accession"])
        self.assertEqual(record["identifiers"]["strain"], "sample-001")
        self.assertEqual(record["collection"]["date"], "2024-03-15")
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
            "test-run-001",
        )
        self.assertFalse(record["quality"]["excluded"])

    def test_preserves_explicit_host_metadata(self):
        record = self.build(
            {
                "accession": "host-sample-001",
                "host": "Homo sapiens",
            }
        )

        self.assertEqual(record["host"], "Homo sapiens")
        self.assertEqual(
            record["sourceMetadata"]["rawFields"]["host"],
            "Homo sapiens",
        )

    def test_missing_host_metadata_is_none(self):
        record = self.build({"accession": "host-sample-002"})

        self.assertIsNone(record["host"])

    def test_preserves_original_source_fields(self):
        source = {
            "strain": "sample-002",
            "sourceAccession": "sample-002",
            "pango_lineage": "JN.1",
            "custom_source_field": "original-value",
        }

        record = self.build(source)

        self.assertEqual(
            record["sourceMetadata"]["rawFields"],
            source,
        )

    def test_separates_classification_types(self):
        record = self.build(
            {
                "accession": "sample-003",
                "pango_lineage": "JN.1",
                "Nextstrain_clade": "24A",
                "serotype": "DENV-2",
                "subtype": "H5N1",
                "genotype": "Genotype III",
            }
        )

        self.assertEqual(
            record["classification"],
            {
                "lineage": "JN.1",
                "clade": "24A",
                "serotype": "DENV-2",
                "subtype": "H5N1",
                "genotype": "Genotype III",
            },
        )

    def test_falls_back_from_missing_preferred_fields(self):
        record = self.build(
            {
                "accession": "?",
                "ACCESSION": "N/A",
                "strain": "valid-sample",
                "sourceAccession": "valid-sample",
                "COLLECTION_DATE": "unknown",
                "date": "2023-08-12",
                "COUNTRY": "?",
                "country": "India",
            }
        )

        self.assertIsNone(record["identifiers"]["accession"])
        self.assertEqual(record["identifiers"]["strain"], "valid-sample")
        self.assertEqual(
            record["collection"]["date"],
            "2023-08-12",
        )
        self.assertEqual(record["collection"]["year"], 2023)
        self.assertEqual(record["collection"]["country"], "India")

    def test_uses_accession_as_source_accession_fallback(self):
        record = self.build({"accession": "sample-004"})

        self.assertEqual(
            record["identifiers"]["sourceAccession"],
            "sample-004",
        )

    def test_rejects_missing_accession(self):
        with self.assertRaisesRegex(ValueError, "sourceAccession or accession"):
            self.build(
                {
                    "accession": "?",
                    "strain": "unknown",
                }
            )

    def test_rejects_strain_without_explicit_source_identity(self):
        with self.assertRaisesRegex(ValueError, "sourceAccession or accession"):
            self.build({"strain": "sample-only"})

    def test_rejects_empty_required_provenance(self):
        with self.assertRaisesRegex(ValueError, "source_id"):
            self.build(
                {"accession": "sample-005"},
                source_id=" ",
            )

    def test_rejects_naive_retrieval_timestamp(self):
        with self.assertRaisesRegex(ValueError, "timezone-aware"):
            self.build(
                {"accession": "sample-006"},
                retrieved_at=datetime(2024, 5, 1),
            )

    def test_handles_missing_collection_metadata(self):
        record = self.build({"accession": "sample-007"})

        self.assertIsNone(record["collection"]["date"])
        self.assertIsNone(record["collection"]["year"])
        self.assertIsNone(record["collection"]["country"])
        self.assertIsNone(record["collection"]["division"])

    def test_accepts_year_only_collection_date(self):
        record = self.build(
            {
                "accession": "date-year",
                "date": "2024",
            }
        )
        self.assertEqual(record["collection"]["date"], "2024")
        self.assertEqual(record["collection"]["year"], 2024)

    def test_accepts_year_and_month_collection_date(self):
        record = self.build(
            {
                "accession": "date-month",
                "date": "2024-03",
            }
        )
        self.assertEqual(record["collection"]["date"], "2024-03")
        self.assertEqual(record["collection"]["year"], 2024)

    def test_rejects_invalid_month(self):
        record = self.build(
            {
                "accession": "date-invalid-month",
                "date": "2024-13",
            }
        )
        self.assertIsNone(record["collection"]["date"])
        self.assertIsNone(record["collection"]["year"])

    def test_rejects_invalid_calendar_date(self):
        record = self.build(
            {
                "accession": "date-invalid-day",
                "date": "2024-02-30",
            }
        )
        self.assertIsNone(record["collection"]["date"])
        self.assertIsNone(record["collection"]["year"])

    def test_rejects_malformed_collection_date(self):
        record = self.build(
            {
                "accession": "date-malformed",
                "date": "2024-invalid",
            }
        )
        self.assertIsNone(record["collection"]["date"])
        self.assertIsNone(record["collection"]["year"])

    def test_rejects_noncanonical_date_formats(self):
        invalid_dates = (
            "20A4",
            "+024",
            "2024-3",
            "2024-2-03",
            "2024/03/15",
            "２０２４",
        )

        for index, invalid_date in enumerate(invalid_dates):
            with self.subTest(collection_date=invalid_date):
                record = self.build(
                    {
                        "accession": f"date-noncanonical-{index}",
                        "date": invalid_date,
                    }
                )

                self.assertIsNone(record["collection"]["date"])
                self.assertIsNone(record["collection"]["year"])

    def test_rejects_year_outside_supported_range(self):
        record = self.build(
            {
                "accession": "date-out-of-range",
                "date": "1800",
            }
        )
        self.assertIsNone(record["collection"]["date"])
        self.assertIsNone(record["collection"]["year"])

    def test_rejects_non_mapping_source_record(self):
        for invalid_record in (None, ["sample-001"]):
            with (
                self.subTest(source_record=invalid_record),
                self.assertRaisesRegex(TypeError, "must be a mapping"),
            ):
                self.build(invalid_record)

    def test_source_record_id_is_stable_across_ingestion_runs(self):
        first = self.build(
            {"accession": "SOURCE-001"},
            ingestion_run_id="run-001",
        )
        second = self.build(
            {"accession": "SOURCE-001"},
            ingestion_run_id="run-002",
        )

        self.assertEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )

    def test_source_record_id_differs_between_sources(self):
        first = self.build({"accession": "SOURCE-002"})
        second = self.build(
            {"accession": "SOURCE-002"},
            source_id="another-provider",
        )

        self.assertNotEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )

    def test_source_record_id_differs_between_pathogens(self):
        first = self.build({"accession": "SOURCE-003"})
        second = self.build(
            {"accession": "SOURCE-003"},
            pathogen_id="influenza",
        )

        self.assertNotEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )

    def test_source_record_id_differs_between_source_accessions(self):
        first = self.build({"accession": "SOURCE-004"})
        second = self.build({"accession": "SOURCE-005"})

        self.assertNotEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )

    def test_source_record_id_uses_explicit_source_accession(self):
        first = self.build(
            {
                "accession": "LOCAL-001",
                "sourceAccession": "PROVIDER-001",
            }
        )
        second = self.build(
            {
                "accession": "LOCAL-002",
                "sourceAccession": "PROVIDER-001",
            }
        )

        self.assertEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )

    def test_source_record_id_normalizes_identity_whitespace(self):
        first = self.build(
            {
                "accession": "SAMPLE-001",
            }
        )
        second = self.build(
            {"accession": " SAMPLE-001 "},
            pathogen_id=" covid19 ",
            source_id=" nextstrain-covid19-open-metadata ",
        )

        self.assertEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )

    def test_source_record_id_supports_unicode_accessions(self):
        first = self.build({"accession": "株式-001"})
        second = self.build({"accession": "株式-001"})

        self.assertEqual(
            first["sourceRecordId"],
            second["sourceRecordId"],
        )
        self.assertEqual(len(first["sourceRecordId"]), 64)


if __name__ == "__main__":
    unittest.main()
