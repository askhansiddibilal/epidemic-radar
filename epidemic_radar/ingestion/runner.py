"""Source-registry-driven ingestion orchestration."""

from collections.abc import Callable
from typing import Any

from epidemic_radar.ingestion.downloader import (
    DownloadResult,
    download_nextstrain_metadata,
)
from epidemic_radar.ingestion.mongo_store import MongoIngestionStore
from epidemic_radar.ingestion.pipeline import IngestionPipeline
from epidemic_radar.ingestion.policy import validate_source_for_ingestion
from epidemic_radar.ingestion.registry import MongoSourceRegistry


def run_registered_ingestion(
    database: Any,
    source_id: str,
    *,
    limit: int = 1000,
    seed: int = 42,
    dry_run: bool = True,
    allow_partial: bool = False,
    downloader: Callable[..., DownloadResult] = download_nextstrain_metadata,
) -> dict[str, Any]:
    """Resolve, policy-check, download, normalize and optionally persist."""

    registry = MongoSourceRegistry(database["source_registry"])
    source = registry.get_source(source_id)

    pipeline = IngestionPipeline()

    # Check policy before making any external HTTP request.
    validate_source_for_ingestion(
        source,
        registered_adapters=pipeline.adapters,
    )

    adapter_id = source["adapterId"]
    if adapter_id != "nextstrain":
        raise ValueError(f"No downloader configured for adapter {adapter_id!r}.")

    downloaded = downloader(
        source,
        limit=limit,
        seed=seed,
    )

    if not isinstance(downloaded, DownloadResult):
        raise TypeError("Downloader must return a DownloadResult.")

    run_source = dict(source)
    run_source["retrievalMethod"] = downloaded.metadata["retrievalMethod"]
    run_source["retrievalParameters"] = downloaded.metadata["retrievalParameters"]

    writer = None if dry_run else MongoIngestionStore(database["sequence_records"])

    report = pipeline.prepare(
        source=run_source,
        source_records=downloaded.records,
        dry_run=dry_run,
        writer=writer,
        allow_partial=allow_partial,
        selection_method=downloaded.metadata["selectionMethod"],
        selection_limit=downloaded.metadata["selectionLimit"],
        selection_seed=downloaded.metadata["selectionSeed"],
    )

    report["download"] = downloaded.metadata
    return report
