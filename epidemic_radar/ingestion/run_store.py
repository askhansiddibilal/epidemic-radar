"""Durable MongoDB persistence for ingestion-run lifecycle records."""

from datetime import UTC, datetime
from typing import Any, ClassVar


class IngestionRunStore:
    """Persist run creation, stage transitions, and terminal outcomes."""

    STAGES = (
        "started",
        "policy_validation",
        "downloading",
        "downloaded",
        "preparing",
        "prepared",
    )

    TERMINAL_STATUSES: ClassVar[frozenset[str]] = frozenset(
        {
            "dry_run",
            "completed",
            "completed_with_rejections",
        }
    )

    PROTECTED_FIELDS: ClassVar[frozenset[str]] = frozenset(
        {
            "runId",
            "status",
            "stage",
            "startedAt",
            "updatedAt",
            "completedAt",
            "stageHistory",
            "errorType",
            "errorMessage",
        }
    )

    def __init__(self, collection: Any):
        self.collection = collection

    @classmethod
    def _validate_fields(cls, fields: dict[str, Any] | None) -> dict[str, Any]:
        if fields is None:
            return {}
        if not isinstance(fields, dict):
            raise TypeError("Run fields must be a dictionary.")
        for name in fields:
            if not isinstance(name, str) or not name:
                raise ValueError("Run field names must be non-empty strings.")
            if "." in name or name.startswith("$"):
                raise ValueError(f"Unsafe MongoDB run field name: {name!r}.")
            if name in cls.PROTECTED_FIELDS:
                raise ValueError(f"Cannot overwrite protected run field: {name}.")
        return dict(fields)

    def start(
        self,
        *,
        run_id: str,
        source: dict[str, Any],
        dry_run: bool,
        limit: int,
        seed: int,
    ) -> None:
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError("run_id must be a non-empty string.")
        if not isinstance(source, dict):
            raise TypeError("source must be a dictionary.")
        for field in ("sourceId", "pathogenId", "adapterId"):
            value = source.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"source must contain a valid {field}.")
        if not isinstance(dry_run, bool):
            raise TypeError("dry_run must be a boolean.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise TypeError("seed must be an integer.")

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
        if stage not in self.STAGES[1:]:
            raise ValueError(f"Invalid ingestion stage: {stage!r}.")
        values = self._validate_fields(fields)
        previous_stage = self.STAGES[self.STAGES.index(stage) - 1]
        now = datetime.now(UTC)
        values.update({"stage": stage, "updatedAt": now})

        result = self.collection.update_one(
            {
                "runId": run_id,
                "status": "running",
                "stage": previous_stage,
            },
            {
                "$set": values,
                "$push": {"stageHistory": {"stage": stage, "at": now}},
            },
        )
        if result.matched_count != 1:
            raise RuntimeError(
                f"Could not transition ingestion run {run_id!r} "
                f"from {previous_stage!r} to {stage!r}."
            )

    def complete(
        self,
        run_id: str,
        *,
        status: str,
        fields: dict[str, Any] | None = None,
    ) -> None:
        if status not in self.TERMINAL_STATUSES:
            raise ValueError(f"Invalid terminal ingestion status: {status!r}.")
        values = self._validate_fields(fields)
        now = datetime.now(UTC)
        values.update(
            {
                "status": status,
                "stage": "finished",
                "updatedAt": now,
                "completedAt": now,
            }
        )

        result = self.collection.update_one(
            {"runId": run_id, "status": "running", "stage": "prepared"},
            {
                "$set": values,
                "$push": {"stageHistory": {"stage": "finished", "at": now}},
            },
        )
        if result.matched_count != 1:
            raise RuntimeError(f"Could not complete prepared ingestion run {run_id!r}.")

    def fail(
        self,
        run_id: str,
        error: Exception,
        fields: dict[str, Any] | None = None,
    ) -> None:
        if not isinstance(error, Exception):
            raise TypeError("error must be an Exception.")

        values = self._validate_fields(fields)
        now = datetime.now(UTC)
        values.update(
            {
                "status": "failed",
                "stage": "failed",
                "updatedAt": now,
                "completedAt": now,
                "errorType": type(error).__name__,
                "errorMessage": str(error)[:2000],
            }
        )

        result = self.collection.update_one(
            {"runId": run_id, "status": "running"},
            {
                "$set": values,
                "$push": {"stageHistory": {"stage": "failed", "at": now}},
            },
        )
        if result.matched_count != 1:
            raise RuntimeError(
                f"Could not record failure for active ingestion run {run_id!r}."
            )
