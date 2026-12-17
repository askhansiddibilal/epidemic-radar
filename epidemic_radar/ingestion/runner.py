"""Source-registry-driven ingestion orchestration with durable run tracking."""

from collections.abc import Callable
from typing import Any
from uuid import uuid4

from pymongo.errors import PyMongoError

from epidemic_radar.ingestion.downloader import (
    DownloadResult,
    download_nextstrain_metadata,
)
from epidemic_radar.ingestion.mongo_store import MongoIngestionStore
from epidemic_radar.ingestion.pipeline import IngestionPipeline
from epidemic_radar.ingestion.policy import validate_source_for_ingestion
from epidemic_radar.ingestion.registry import MongoSourceRegistry
from epidemic_radar.ingestion.run_store import IngestionRunStore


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
    """Resolve, policy-check, download, normalize and optionally persist.

    A durable ingestion-run document is created before policy validation or
    network access. Failures are recorded and the original exception re-raised.
    """

    if not isinstance(dry_run, bool):
        raise TypeError("dry_run must be a boolean.")
    if not isinstance(allow_partial, bool):
        raise TypeError("allow_partial must be a boolean.")
    if allow_partial and dry_run:
        raise ValueError("allow_partial cannot be used during a dry run.")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("limit must be a positive integer.")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise TypeError("seed must be an integer.")

    registry = MongoSourceRegistry(database["source_registry"])
    source = registry.get_source(source_id)

    pipeline = IngestionPipeline()
    run_id = str(uuid4())
    run_store = IngestionRunStore(database["ingestion_runs"])

    run_store.start(
        run_id=run_id,
        source=source,
        dry_run=dry_run,
        limit=limit,
        seed=seed,
    )

    try:
        run_store.update(run_id, "policy_validation")
        validate_source_for_ingestion(
            source,
            registered_adapters=pipeline.adapters,
        )

        adapter_id = source["adapterId"]
        if adapter_id != "nextstrain":
            raise ValueError(f"No downloader configured for adapter {adapter_id!r}.")

        run_store.update(run_id, "downloading")
        downloaded = downloader(source, limit=limit, seed=seed)

        if not isinstance(downloaded, DownloadResult):
            raise TypeError("Downloader must return a DownloadResult.")

        run_store.update(
            run_id,
            "downloaded",
            {
                "download": downloaded.metadata,
                "downloadedRecordCount": len(downloaded.records),
            },
        )

        run_source = dict(source)
        run_source["retrievalMethod"] = downloaded.metadata["retrievalMethod"]
        run_source["retrievalParameters"] = downloaded.metadata["retrievalParameters"]

        writer = None if dry_run else MongoIngestionStore(database["sequence_records"])

        run_store.update(run_id, "preparing")
        report = pipeline.prepare(
            source=run_source,
            source_records=downloaded.records,
            dry_run=dry_run,
            writer=writer,
            allow_partial=allow_partial,
            run_id=run_id,
            selection_method=downloaded.metadata["selectionMethod"],
            selection_limit=downloaded.metadata["selectionLimit"],
            selection_seed=downloaded.metadata["selectionSeed"],
        )

        report["download"] = downloaded.metadata

        summary = {
            key: value
            for key, value in report.items()
            if key not in {"records", "download", "status", "runId"}
        }
        summary["resultStatus"] = report["status"]
        summary["download"] = downloaded.metadata

        run_store.update(run_id, "prepared", summary)

        terminal_status = report["status"]
        if terminal_status == "failed":
            error = RuntimeError("Ingestion produced no valid records.")
            run_store.fail(run_id, error)
        else:
            run_store.complete(
                run_id,
                status=terminal_status,
            )

        return report

    except Exception as error:
        try:
            write_result = getattr(error, "write_result", None)
            failure_fields = (
                {"writeResult": write_result}
                if isinstance(write_result, dict)
                else None
            )
            run_store.fail(run_id, error, fields=failure_fields)
        except (
            PyMongoError,
            RuntimeError,
            OSError,
            ValueError,
            TypeError,
        ) as tracking_error:
            error.add_note(
                "Additionally, the ingestion-run failure could not be "
                f"persisted: {tracking_error!r}"
            )
        raise
