"""Tests for the shared metadata adapter contract."""

import unittest

from epidemic_radar.ingestion.adapters.base import MetadataAdapter
from epidemic_radar.ingestion.adapters.nextstrain import (
    NextstrainAdapter,
    adapt_nextstrain_record,
    get_nextstrain_adapter,
)


class TestAdapterContract(unittest.TestCase):
    def setUp(self):
        self.source_record = {
            "strain": "NC_000001",
            "date": "2024-05-10",
            "country": "India",
            "pango_lineage": "XBB.1.5",
            "Nextstrain_clade": "24A",
        }

    def test_nextstrain_adapter_satisfies_protocol(self):
        adapter = NextstrainAdapter()

        self.assertIsInstance(adapter, MetadataAdapter)

    def test_class_and_legacy_function_return_same_result(self):
        adapter = NextstrainAdapter()

        class_result = adapter.adapt_record(self.source_record)
        function_result = adapt_nextstrain_record(self.source_record)

        self.assertEqual(class_result, function_result)

    def test_factory_returns_compatible_adapter(self):
        adapter = get_nextstrain_adapter()

        self.assertIsInstance(adapter, MetadataAdapter)

    def test_adapter_returns_standardized_fields(self):
        adapter = NextstrainAdapter()

        result = adapter.adapt_record(self.source_record)

        self.assertNotIn("accession", result)
        self.assertEqual(result["strain"], "NC_000001")
        self.assertEqual(result["sourceAccession"], "NC_000001")
        self.assertEqual(result["COLLECTION_DATE"], "2024-05-10")
        self.assertEqual(result["COUNTRY"], "India")
        self.assertEqual(result["clade"], "24A")


if __name__ == "__main__":
    unittest.main()
