"""Policy-gated orchestration for sequence metadata ingestion."""

from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from epidemic_radar.ingestion.adapters.nextstrain import NextstrainAdapter
from epidemic_radar.ingestion.policy import validate_source_for_ingestion
from epidemic_radar.ingestion.record import build_sequence_record


class IngestionError(RuntimeError):
    """Raised when an ingestion run cannot be completed safely."""


class IngestionPipeline:
    """Adapt and normalize source records without owning download or DB access."""

    def __init__(self, adapters: Mapping[str, Any] | None = None):
        self.adapters = dict(adapters or {"nextstrain": NextstrainAdapter()})

    def prepare(
        self,
        *,
        source: Mapping[str, Any],
        source_records: Iterable[Mapping[str, Any]],
        dry_run: bool = True,
        writer: Any | None = None,
        allow_partial: bool = False,
        run_id: str | None = None,
        retrieved_at: datetime | None = None,
        selection_method: str | None = None,
        selection_limit: int | None = None,
        selection_seed: int | str | None = None,
    ) -> dict[str, Any]:
        """Prepare records and return a structured report with rejection counts."""

        validate_source_for_ingestion(
            source,
            registered_adapters=self.adapters,
        )

        adapter_id = source["adapterId"]
        adapter = self.adapters.get(adapter_id)
        if adapter is None:
            raise IngestionError(f"No adapter instance configured for {adapter_id}.")

        if not isinstance(dry_run, bool):
            raise TypeError("dry_run must be a boolean.")

        if not isinstance(allow_partial, bool):
            raise TypeError("allow_partial must be a boolean.")

        if not dry_run and writer is None:
            raise IngestionError("A writer is required when dry_run is False.")

        run_id = run_id or str(uuid4())
        timestamp = retrieved_at or datetime.now(UTC)
        prepared = []
        rejections = []
        records_seen = 0

        for index, raw_record in enumerate(source_records):
            records_seen += 1

            try:
                if not isinstance(raw_record, Mapping):
                    raise TypeError("Source record must be a mapping.")

                adapted = adapter.adapt_record(raw_record)

                record = build_sequence_record(
                    pathogen_id=source["pathogenId"],
                    source_id=source["sourceId"],
                    source_name=source["sourceName"],
                    source_url=source["url"],
                    ingestion_run_id=run_id,
                    source_record=adapted,
                    raw_source_record=raw_record,
                    retrieved_at=timestamp,
                    dataset_id=source.get("datasetId"),
                    dataset_version=source.get("datasetVersion"),
                    policy_status_at_ingestion=source["policyStatus"],
                    retrieval_method=source.get("retrievalMethod"),
                    retrieval_parameters=source.get("retrievalParameters"),
                    selection_method=selection_method,
                    selection_limit=selection_limit,
                    selection_seed=selection_seed,
                )
                prepared.append(record)

            except (TypeError, ValueError) as error:
                rejections.append(
                    {
                        "recordIndex": index,
                        "errorType": type(error).__name__,
                        "reason": str(error),
                    }
                )

        if records_seen and not prepared:
            status = "failed"
        elif rejections:
            status = "completed_with_rejections"
        else:
            status = "completed"

        write_result = None
        write_skipped_reason = None

        if not dry_run and prepared:
            if rejections and not allow_partial:
                write_skipped_reason = (
                    "Partial ingestion is disabled. Set allow_partial=True "
                    "to explicitly authorize writing valid records."
                )
            else:
                write_result = writer.write_records(prepared)

        return {
            "runId": run_id,
            "sourceId": source["sourceId"],
            "pathogenId": source["pathogenId"],
            "adapterId": adapter_id,
            "status": ("dry_run" if dry_run and status == "completed" else status),
            "dryRun": dry_run,
            "allowPartial": allow_partial,
            "writeSkippedReason": write_skipped_reason,
            "recordsSeen": records_seen,
            "recordsPrepared": len(prepared),
            "recordsRejected": len(rejections),
            "rejectionCounts": dict(Counter(item["errorType"] for item in rejections)),
            "rejections": rejections,
            "writeResult": write_result,
            "records": prepared,
        }
