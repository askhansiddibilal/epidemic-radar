"""Durable MongoDB persistence for ingestion-run lifecycle records."""

from datetime import UTC, datetime
from typing import Any


class IngestionRunStore:
    """Persist run creation, stage transitions, and terminal outcomes."""

    def __init__(self, collection: Any):
        self.collection = collection

    def start(
        self,
        *,
        run_id: str,
        source: dict[str, Any],
        dry_run: bool,
        limit: int,
        seed: int,
    ) -> None:
        now = datetime.now(UTC)
        self.collection.create_index(
            [("runId", 1)],
            unique=True,
            name="unique_ingestion_run_id",
        )
        self.collection.insert_one(
            {
                "runId": run_id,
                "sourceId": source["sourceId"],
                "pathogenId": source["pathogenId"],
                "adapterId": source["adapterId"],
                "dryRun": dry_run,
                "status": "running",
                "stage": "started",
                "startedAt": now,
                "updatedAt": now,
                "completedAt": None,
                "parameters": {"limit": limit, "seed": seed},
                "stageHistory": [{"stage": "started", "at": now}],
            }
        )

    def update(
        self,
        run_id: str,
        stage: str,
        fields: dict[str, Any] | None = None,
    ) -> None:
        now = datetime.now(UTC)
        values = {
            "stage": stage,
            "updatedAt": now,
            **(fields or {}),
        }
        result = self.collection.update_one(
            {"runId": run_id, "status": "running"},
            {
                "$set": values,
                "$push": {"stageHistory": {"stage": stage, "at": now}},
            },
        )
        if result.matched_count != 1:
            raise RuntimeError(f"Could not update active ingestion run {run_id!r}.")

    def complete(
        self,
        run_id: str,
        *,
        status: str,
        fields: dict[str, Any] | None = None,
    ) -> None:
        if status not in {
            "dry_run",
            "completed",
            "completed_with_rejections",
            "failed",
        }:
            raise ValueError(f"Invalid terminal ingestion status: {status!r}.")

        now = datetime.now(UTC)
        values = {
            "status": status,
            "stage": "finished",
            "updatedAt": now,
            "completedAt": now,
            **(fields or {}),
        }
        result = self.collection.update_one(
            {"runId": run_id, "status": "running"},
            {
                "$set": values,
                "$push": {"stageHistory": {"stage": "finished", "at": now}},
            },
        )
        if result.matched_count != 1:
            raise RuntimeError(f"Could not complete active ingestion run {run_id!r}.")

    def fail(self, run_id: str, error: Exception) -> None:
        now = datetime.now(UTC)
        result = self.collection.update_one(
            {"runId": run_id, "status": "running"},
            {
                "$set": {
                    "status": "failed",
                    "stage": "failed",
                    "errorType": type(error).__name__,
                    "errorMessage": str(error)[:2000],
                    "updatedAt": now,
                    "completedAt": now,
                },
                "$push": {"stageHistory": {"stage": "failed", "at": now}},
            },
        )
        if result.matched_count != 1:
            raise RuntimeError(f"Could not mark ingestion run {run_id!r} as failed.")
