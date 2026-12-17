import unittest

from epidemic_radar.ingestion.downloader import DownloadResult
from epidemic_radar.ingestion.policy import SourcePolicyError
from epidemic_radar.ingestion.runner import run_registered_ingestion


def source_document(**overrides):
    source = {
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
    source.update(overrides)
    return source


class FakeCollection:
    def __init__(self, document=None):
        self.document = document
        self.find_calls = []

    def find_one(self, query):
        self.find_calls.append(query)
        if self.document and self.document.get("sourceId") == query["sourceId"]:
            return dict(self.document)
        return None


class FakeDatabase:
    def __init__(self, source):
        self.collections = {
            "source_registry": FakeCollection(source),
            "sequence_records": FakeCollection(),
        }

    def __getitem__(self, name):
        return self.collections[name]


class TestRegisteredIngestionRunner(unittest.TestCase):
    def setUp(self):
        self.database = FakeDatabase(source_document())
        self.download_result = DownloadResult(
            records=[
                {
                    "strain": "sample-001",
                    "date": "2025-01-01",
                    "country": "India",
                    "pango_lineage": "XBB.1",
                }
            ],
            metadata={
                "retrievalMethod": "mocked_http",
                "retrievalParameters": {
                    "format": "tsv.xz",
                    "samplingMethod": "reservoir",
                    "samplingSeed": 42,
                    "selectionLimit": 10,
                },
                "selectionMethod": "reservoir",
                "selectionSeed": 42,
                "selectionLimit": 10,
                "rowsSeen": 1,
                "eligibleRows": 1,
                "recordsSelected": 1,
            },
        )

    def test_runs_registry_to_pipeline_as_dry_run(self):
        calls = []

        def fake_downloader(source, *, limit, seed):
            calls.append((source["sourceId"], limit, seed))
            return self.download_result

        result = run_registered_ingestion(
            self.database,
            "test-nextstrain",
            limit=10,
            seed=42,
            dry_run=True,
            downloader=fake_downloader,
        )

        self.assertEqual(calls, [("test-nextstrain", 10, 42)])
        self.assertEqual(result["status"], "dry_run")
        self.assertEqual(result["recordsPrepared"], 1)
        self.assertEqual(result["recordsRejected"], 0)
        self.assertEqual(
            result["records"][0]["provenance"]["selection"]["method"],
            "reservoir",
        )

    def test_unreviewed_source_is_blocked_before_download(self):
        self.database = FakeDatabase(source_document(policyStatus="not_reviewed"))
        calls = []

        def forbidden_downloader(*args, **kwargs):
            calls.append(True)
            raise AssertionError("Downloader must not be called.")

        with self.assertRaises(SourcePolicyError):
            run_registered_ingestion(
                self.database,
                "test-nextstrain",
                downloader=forbidden_downloader,
            )

        self.assertEqual(calls, [])

    def test_disabled_automatic_ingestion_is_blocked_before_download(self):
        self.database = FakeDatabase(source_document(automaticIngestionEnabled=False))
        calls = []

        with self.assertRaises(SourcePolicyError):
            run_registered_ingestion(
                self.database,
                "test-nextstrain",
                downloader=lambda *args, **kwargs: calls.append(True),
            )

        self.assertEqual(calls, [])

    def test_unverified_technical_status_is_blocked(self):
        self.database = FakeDatabase(
            source_document(technicalStatus="previously_ingested")
        )

        with self.assertRaises(SourcePolicyError):
            run_registered_ingestion(
                self.database,
                "test-nextstrain",
                downloader=lambda *args, **kwargs: self.download_result,
            )


if __name__ == "__main__":
    unittest.main()
