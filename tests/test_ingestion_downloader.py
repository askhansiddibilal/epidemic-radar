import io
import lzma
import unittest
from unittest.mock import patch

from epidemic_radar.ingestion.downloader import (
    DownloadLimitExceeded,
    download_nextstrain_metadata,
)

SOURCE = {
    "url": "https://data.nextstrain.org/metadata.tsv.xz",
    "dataFormat": "tsv.xz",
}


class FakeResponse:
    def __init__(self, content):
        self.raw = io.BytesIO(content)
        self.status_code = 200
        self.closed = False

    def raise_for_status(self):
        return None

    def close(self):
        self.closed = True


def compressed_tsv(count=30):
    lines = ["accession\tstrain\tdate\tcountry"]
    for index in range(count):
        lines.append(f"ACC-{index:03}\tstrain-{index:03}\t2025-01-01\tIndia")
    return lzma.compress(("\n".join(lines) + "\n").encode("utf-8"))


class TestNextstrainDownloader(unittest.TestCase):
    def test_downloads_and_selects_requested_sample(self):
        response = FakeResponse(compressed_tsv(30))

        with patch(
            "epidemic_radar.ingestion.downloader.requests.get",
            return_value=response,
        ) as request:
            result = download_nextstrain_metadata(
                SOURCE,
                limit=7,
                seed=42,
            )

        self.assertEqual(len(result.records), 7)
        self.assertEqual(result.metadata["rowsSeen"], 30)
        self.assertEqual(result.metadata["eligibleRows"], 30)
        self.assertEqual(result.metadata["recordsSelected"], 7)
        self.assertEqual(result.metadata["selectionMethod"], "reservoir")
        self.assertEqual(result.metadata["selectionSeed"], 42)
        self.assertTrue(response.closed)
        request.assert_called_once()
        self.assertIs(request.call_args.kwargs["allow_redirects"], False)

    def test_sampling_is_reproducible_for_same_seed(self):
        content = compressed_tsv(100)

        with patch(
            "epidemic_radar.ingestion.downloader.requests.get",
            side_effect=lambda *args, **kwargs: FakeResponse(content),
        ):
            first = download_nextstrain_metadata(SOURCE, limit=10, seed=123)
            second = download_nextstrain_metadata(SOURCE, limit=10, seed=123)

        self.assertEqual(first.records, second.records)

    def test_sampling_does_not_exceed_available_records(self):
        with patch(
            "epidemic_radar.ingestion.downloader.requests.get",
            return_value=FakeResponse(compressed_tsv(3)),
        ):
            result = download_nextstrain_metadata(SOURCE, limit=20, seed=42)

        self.assertEqual(len(result.records), 3)

    def test_rejects_unsupported_format_before_http(self):
        with (
            patch("epidemic_radar.ingestion.downloader.requests.get") as request,
            self.assertRaisesRegex(ValueError, "only tsv.xz"),
        ):
            download_nextstrain_metadata({**SOURCE, "dataFormat": "json"})

        request.assert_not_called()

    def test_rejects_unapproved_https_host_before_http(self):
        with (
            patch("epidemic_radar.ingestion.downloader.requests.get") as request,
            self.assertRaisesRegex(ValueError, "approved Nextstrain host"),
        ):
            download_nextstrain_metadata(
                {**SOURCE, "url": "https://example.org/data.tsv.xz"}
            )

        request.assert_not_called()

    def test_rejects_nonstandard_port_before_http(self):
        with (
            patch("epidemic_radar.ingestion.downloader.requests.get") as request,
            self.assertRaisesRegex(ValueError, "approved Nextstrain host"),
        ):
            download_nextstrain_metadata(
                {**SOURCE, "url": "https://data.nextstrain.org:8443/data.tsv.xz"}
            )

        request.assert_not_called()

    def test_rejects_non_https_url_before_http(self):
        with (
            patch("epidemic_radar.ingestion.downloader.requests.get") as request,
            self.assertRaisesRegex(ValueError, "HTTPS"),
        ):
            download_nextstrain_metadata(
                {**SOURCE, "url": "http://data.nextstrain.org/data.tsv.xz"}
            )

        request.assert_not_called()

    def test_rejects_redirect_without_following_it(self):
        response = FakeResponse(compressed_tsv(1))
        response.status_code = 302

        with (
            patch(
                "epidemic_radar.ingestion.downloader.requests.get",
                return_value=response,
            ) as request,
            self.assertRaisesRegex(ValueError, "redirect"),
        ):
            download_nextstrain_metadata(SOURCE)

        self.assertIs(request.call_args.kwargs["allow_redirects"], False)
        self.assertTrue(response.closed)

    def test_rejects_invalid_limit(self):
        for value in (0, -1, True, 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                download_nextstrain_metadata(SOURCE, limit=value)

    def test_rejects_invalid_seed(self):
        with self.assertRaises(TypeError):
            download_nextstrain_metadata(SOURCE, seed=1.5)

    def test_rejects_invalid_timeout(self):
        invalid_values = (
            None,
            10,
            (10,),
            (10, 20, 30),
            (0, 10),
            (-1, 10),
            (True, 10),
            (10, float("inf")),
            (10, float("nan")),
            ("10", 20),
        )

        for value in invalid_values:
            with self.subTest(value=value), self.assertRaises(ValueError):
                download_nextstrain_metadata(SOURCE, timeout=value)

    def test_rejects_compressed_download_over_limit(self):
        response = FakeResponse(compressed_tsv(30))

        with (
            patch(
                "epidemic_radar.ingestion.downloader.requests.get",
                return_value=response,
            ),
            self.assertRaisesRegex(DownloadLimitExceeded, "Compressed download"),
        ):
            download_nextstrain_metadata(
                SOURCE,
                max_compressed_bytes=10,
            )

        self.assertTrue(response.closed)

    def test_rejects_decompressed_data_over_limit(self):
        response = FakeResponse(compressed_tsv(30))

        with (
            patch(
                "epidemic_radar.ingestion.downloader.requests.get",
                return_value=response,
            ),
            self.assertRaisesRegex(DownloadLimitExceeded, "Decompressed data"),
        ):
            download_nextstrain_metadata(
                SOURCE,
                max_decompressed_bytes=50,
            )

        self.assertTrue(response.closed)

    def test_rejects_tsv_over_row_limit(self):
        response = FakeResponse(compressed_tsv(10))

        with (
            patch(
                "epidemic_radar.ingestion.downloader.requests.get",
                return_value=response,
            ),
            self.assertRaisesRegex(DownloadLimitExceeded, "row count"),
        ):
            download_nextstrain_metadata(
                SOURCE,
                max_rows=5,
            )

        self.assertTrue(response.closed)

    def test_rejects_invalid_resource_limits(self):
        invalid_values = (0, -1, True, 1.5)

        for parameter in (
            "max_compressed_bytes",
            "max_decompressed_bytes",
            "max_rows",
        ):
            for value in invalid_values:
                with (
                    self.subTest(parameter=parameter, value=value),
                    self.assertRaises(ValueError),
                ):
                    download_nextstrain_metadata(
                        SOURCE,
                        **{parameter: value},
                    )

    def test_enforces_overall_processing_deadline(self):
        response = FakeResponse(compressed_tsv(2))

        with (
            patch(
                "epidemic_radar.ingestion.downloader.requests.get",
                return_value=response,
            ),
            patch(
                "epidemic_radar.ingestion.downloader.time.monotonic",
                side_effect=[0.0, 2.0],
            ),
            self.assertRaisesRegex(DownloadLimitExceeded, "processing time limit"),
        ):
            download_nextstrain_metadata(
                SOURCE,
                max_duration_seconds=1,
            )

        self.assertTrue(response.closed)

    def test_rejects_invalid_processing_deadline(self):
        for value in (0, -1, True, float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                download_nextstrain_metadata(
                    SOURCE,
                    max_duration_seconds=value,
                )

    def test_records_processing_deadline_in_metadata(self):
        response = FakeResponse(compressed_tsv(1))

        with patch(
            "epidemic_radar.ingestion.downloader.requests.get",
            return_value=response,
        ) as request:
            result = download_nextstrain_metadata(
                SOURCE,
                max_duration_seconds=120,
            )

        self.assertEqual(
            result.metadata["retrievalParameters"]["maxDurationSeconds"],
            120,
        )
        self.assertLessEqual(request.call_args.kwargs["timeout"][1], 120)

    def test_rejects_invalid_utf8(self):
        content = lzma.compress(b"accession\tstrain\nACC-1\tstrain-1\n\xff")
        response = FakeResponse(content)

        with (
            patch(
                "epidemic_radar.ingestion.downloader.requests.get",
                return_value=response,
            ),
            self.assertRaises(UnicodeDecodeError),
        ):
            download_nextstrain_metadata(SOURCE)

        self.assertTrue(response.closed)


if __name__ == "__main__":
    unittest.main()
