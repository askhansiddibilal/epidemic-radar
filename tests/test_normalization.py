import unittest

from epidemic_radar.ingestion.normalization import (
    clean_value,
    normalize_classifications,
)


class TestCleanValue(unittest.TestCase):
    def test_strips_whitespace(self):
        self.assertEqual(clean_value("  JN.1  "), "JN.1")

    def test_returns_none_for_missing_values(self):
        for value in (None, "", " ", "?", "N/A", "unknown", "null"):
            with self.subTest(value=value):
                self.assertIsNone(clean_value(value))

    def test_converts_non_string_values(self):
        self.assertEqual(clean_value(2024), "2024")


class TestNormalizeClassifications(unittest.TestCase):
    def test_preserves_distinct_classifications(self):
        record = {
            "pango_lineage": "JN.1",
            "Nextstrain_clade": "24A",
            "serotype": "DENV-2",
            "subtype": "H5N1",
            "genotype": "Genotype III",
        }

        result = normalize_classifications(record)

        self.assertEqual(
            result,
            {
                "lineage": "JN.1",
                "clade": "24A",
                "serotype": "DENV-2",
                "subtype": "H5N1",
                "genotype": "Genotype III",
            },
        )

    def test_supports_lineage_alias(self):
        self.assertEqual(
            normalize_classifications({"lineage": "B.1.1.7"}),
            {"lineage": "B.1.1.7"},
        )

    def test_prefers_primary_lineage_field(self):
        result = normalize_classifications(
            {
                "lineage": "B.1.1.7",
                "pango_lineage": "JN.1",
            }
        )

        self.assertEqual(result["lineage"], "B.1.1.7")

    def test_skips_missing_classifications(self):
        result = normalize_classifications(
            {
                "pango_lineage": "unknown",
                "Nextstrain_clade": "?",
                "serotype": None,
                "subtype": "",
            }
        )

        self.assertEqual(result, {})

    def test_does_not_infer_classifications(self):
        record = {
            "country": "India",
            "collection_date": "2024-01-01",
            "pathogenId": "dengue",
        }

        self.assertEqual(normalize_classifications(record), {})


if __name__ == "__main__":
    unittest.main()
