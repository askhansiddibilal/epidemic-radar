"""Resource-bounded streaming downloader for registered Nextstrain metadata."""

import csv
import io
import lzma
import math
import random
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import requests

from epidemic_radar.ingestion.normalization import clean_value

DEFAULT_MAX_COMPRESSED_BYTES = 100 * 1024 * 1024
DEFAULT_MAX_DECOMPRESSED_BYTES = 1024 * 1024 * 1024
DEFAULT_MAX_ROWS = 5_000_000
DEFAULT_MAX_DURATION_SECONDS = 600.0
ALLOWED_NEXTSTRAIN_HOSTS = frozenset({"data.nextstrain.org"})


class DownloadLimitExceeded(ValueError):
    """Raised when a configured download or processing limit is exceeded."""


class _LimitedReader(io.RawIOBase):
    """Count bytes read and enforce byte and elapsed-time limits."""

    def __init__(
        self,
        source: Any,
        maximum: int,
        description: str,
        deadline: float,
    ):
        self.source = source
        self.maximum = maximum
        self.description = description
        self.deadline = deadline
        self.bytes_read = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        _check_deadline(self.deadline)
        remaining = self.maximum - self.bytes_read
        chunk = self.source.read(min(len(buffer), remaining + 1))
        _check_deadline(self.deadline)

        if not chunk:
            return 0

        if len(chunk) > remaining:
            raise DownloadLimitExceeded(
                f"{self.description} exceeded the configured "
                f"limit of {self.maximum:,} bytes."
            )

        buffer[: len(chunk)] = chunk
        self.bytes_read += len(chunk)
        return len(chunk)


def _check_deadline(deadline: float) -> None:
    if time.monotonic() >= deadline:
        raise DownloadLimitExceeded(
            "Download exceeded the configured processing time limit."
        )


@dataclass
class DownloadResult:
    records: list[dict[str, Any]]
    metadata: dict[str, Any]


def _validate_positive_limit(value: Any, name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{name} must be a positive integer.")


def _validate_duration(value: Any) -> None:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError("max_duration_seconds must be a positive finite number.")


def _validate_timeout(value: Any) -> None:
    if not isinstance(value, tuple) or len(value) != 2:
        raise ValueError("timeout must be a (connect, read) tuple.")

    for part in value:
        if (
            isinstance(part, bool)
            or not isinstance(part, (int, float))
            or not math.isfinite(part)
            or part <= 0
        ):
            raise ValueError("timeout values must be positive finite numbers.")


def download_nextstrain_metadata(
    source: dict[str, Any],
    *,
    limit: int = 1000,
    seed: int = 42,
    timeout: tuple[int, int] = (15, 30),
    max_compressed_bytes: int = DEFAULT_MAX_COMPRESSED_BYTES,
    max_decompressed_bytes: int = DEFAULT_MAX_DECOMPRESSED_BYTES,
    max_rows: int = DEFAULT_MAX_ROWS,
    max_duration_seconds: float = DEFAULT_MAX_DURATION_SECONDS,
) -> DownloadResult:
    """Stream an approved Nextstrain XZ TSV with bounded resources."""

    _validate_positive_limit(limit, "limit")
    _validate_positive_limit(max_compressed_bytes, "max_compressed_bytes")
    _validate_positive_limit(max_decompressed_bytes, "max_decompressed_bytes")
    _validate_positive_limit(max_rows, "max_rows")
    _validate_duration(max_duration_seconds)
    _validate_timeout(timeout)

    if isinstance(seed, bool) or not isinstance(seed, (int, str)):
        raise TypeError("seed must be an integer or string.")

    if source.get("dataFormat") != "tsv.xz":
        raise ValueError("Nextstrain downloader supports only tsv.xz.")

    url = source.get("url")
    try:
        parsed = urlsplit(url)
        valid_url = (
            parsed.scheme == "https"
            and parsed.hostname in ALLOWED_NEXTSTRAIN_HOSTS
            and parsed.port in (None, 443)
            and parsed.username is None
            and parsed.password is None
            and not parsed.fragment
        )
    except (TypeError, ValueError):
        valid_url = False

    if not valid_url:
        raise ValueError(
            "Downloader requires an HTTPS URL on an approved Nextstrain host."
        )

    started_at = time.monotonic()
    deadline = started_at + max_duration_seconds
    request_timeout = (timeout[0], min(timeout[1], max_duration_seconds))

    response = requests.get(
        url,
        stream=True,
        timeout=request_timeout,
        allow_redirects=False,
        headers={"User-Agent": "EpidemicRadar/0.2"},
    )

    rng = random.Random(seed)
    reservoir: list[tuple[int, dict[str, Any]]] = []
    rows_seen = 0
    eligible_rows = 0

    try:
        response.raise_for_status()

        if 300 <= response.status_code < 400:
            raise ValueError(
                "Source endpoint returned a redirect; redirects are disabled."
            )

        compressed_reader = io.BufferedReader(
            _LimitedReader(
                response.raw,
                max_compressed_bytes,
                "Compressed download",
                deadline,
            )
        )

        with lzma.LZMAFile(compressed_reader, mode="rb") as decompressed:
            bounded_decompressed = io.BufferedReader(
                _LimitedReader(
                    decompressed,
                    max_decompressed_bytes,
                    "Decompressed data",
                    deadline,
                )
            )

            with io.TextIOWrapper(
                bounded_decompressed,
                encoding="utf-8",
                errors="strict",
                newline="",
            ) as text_stream:
                reader = csv.DictReader(text_stream, delimiter="\t")

                if not reader.fieldnames:
                    raise ValueError("Downloaded TSV has no header.")

                for row in reader:
                    _check_deadline(deadline)

                    if rows_seen >= max_rows:
                        raise DownloadLimitExceeded(
                            f"TSV row count exceeded the configured "
                            f"limit of {max_rows:,} rows."
                        )

                    rows_seen += 1

                    if not isinstance(row, dict):
                        continue

                    identity = (
                        clean_value(row.get("accession"))
                        or clean_value(row.get("ACCESSION"))
                        or clean_value(row.get("strain"))
                    )

                    if identity is None:
                        continue

                    eligible_rows += 1

                    if len(reservoir) < limit:
                        reservoir.append((eligible_rows - 1, dict(row)))
                    else:
                        replacement = rng.randrange(eligible_rows)
                        if replacement < limit:
                            reservoir[replacement] = (
                                eligible_rows - 1,
                                dict(row),
                            )
    finally:
        response.close()

    _check_deadline(deadline)
    reservoir.sort(key=lambda item: item[0])
    records = [row for _, row in reservoir]

    metadata = {
        "retrievalMethod": "streaming_http",
        "retrievalParameters": {
            "format": "tsv.xz",
            "samplingMethod": "reservoir",
            "samplingSeed": seed,
            "selectionLimit": limit,
            "maxCompressedBytes": max_compressed_bytes,
            "maxDecompressedBytes": max_decompressed_bytes,
            "maxRows": max_rows,
            "maxDurationSeconds": max_duration_seconds,
        },
        "selectionMethod": "reservoir",
        "selectionSeed": seed,
        "selectionLimit": limit,
        "rowsSeen": rows_seen,
        "eligibleRows": eligible_rows,
        "recordsSelected": len(records),
        "elapsedSeconds": round(time.monotonic() - started_at, 3),
        "samplingWarning": (
            "A reproducible metadata sample, not a representative "
            "epidemiological sample."
        ),
    }

    return DownloadResult(records=records, metadata=metadata)
