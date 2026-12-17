import lzma
import unittest
from datetime import UTC, datetime
from unittest.mock import Mock, patch

from scripts.epidemic_radar_download import (
    download_records,
    parse_year,
)


class TestParseYear(unittest.TestCase):
    def test_valid_date(self):
        self.assertEqual(parse_year("2024-05-12"), 2024)

    def test_year_only(self):
        self.assertEqual(parse_year("2020"), 2020)

    def test_empty_date(self):
        self.assertIsNone(parse_year(""))

    def test_invalid_date(self):
        self.assertIsNone(parse_year("unknown"))

    def test_out_of_range_year(self):
        self.assertIsNone(parse_year("1800-01-01"))


class TestDownloadRecords(unittest.TestCase):
    def make_response(self, content):
        response = Mock()
        response.content = lzma.compress(content.encode("utf-8"))
        response.raise_for_status.return_value = None
        return response

    @patch("scripts.epidemic_radar_download.requests.get")
    def test_normalizes_nextstrain_metadata(self, mock_get):
        metadata = (
            "strain\tdate\tcountry\tdivision\tpango_lineage\t"
            "Nextstrain_clade\thost\n"
            "sample-001\t2024-03-15\tIndia\tKarnataka\tJN.1\t"
            "24A\tHuman\n"
        )

        mock_get.return_value = self.make_response(metadata)

        records = download_records(10, "test-run")

        self.assertEqual(len(records), 1)

        record = records[0]

        self.assertEqual(record["pathogenId"], "covid19")
        self.assertEqual(record["accession"], "sample-001")
        self.assertEqual(record["COUNTRY"], "India")
        self.assertEqual(record["COUNTRY_ONLY"], "India")
        self.assertEqual(record["country"], "India")
        self.assertEqual(record["COLLECTION_DATE"], "2024-03-15")
        self.assertEqual(record["YEAR"], 2024)
        self.assertEqual(record["DATE"], 2024)
        self.assertEqual(record["pango_lineage"], "JN.1")
        self.assertEqual(record["clade"], "24A")
        self.assertEqual(record["host"], "Human")
        self.assertEqual(record["ingestionRunId"], "test-run")
        self.assertFalse(record["excluded"])

        self.assertIsInstance(record["fetchedAt"], datetime)
        self.assertEqual(record["fetchedAt"].tzinfo, UTC)

        mock_get.assert_called_once()

    @patch("scripts.epidemic_radar_download.requests.get")
    def test_skips_rows_without_valid_identifiers(self, mock_get):
        metadata = (
            "strain\tdate\tcountry\n"
            "\t2024-01-01\tIndia\n"
            "?\t2024-01-02\tIndia\n"
            "N/A\t2024-01-03\tIndia\n"
            "valid-sample\t2024-01-04\tIndia\n"
        )

        mock_get.return_value = self.make_response(metadata)

        records = download_records(10, "test-run")

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["accession"], "valid-sample")

    @patch("scripts.epidemic_radar_download.requests.get")
    def test_respects_requested_record_limit(self, mock_get):
        metadata = (
            "strain\tdate\tcountry\n"
            "sample-001\t2024-01-01\tIndia\n"
            "sample-002\t2024-01-02\tIndia\n"
            "sample-003\t2024-01-03\tIndia\n"
        )

        mock_get.return_value = self.make_response(metadata)

        records = download_records(2, "test-run")

        self.assertEqual(len(records), 2)
        self.assertEqual(
            [record["accession"] for record in records],
            ["sample-001", "sample-002"],
        )


if __name__ == "__main__":
    unittest.main()
