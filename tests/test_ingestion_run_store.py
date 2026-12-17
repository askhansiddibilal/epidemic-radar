import unittest
from types import SimpleNamespace

from epidemic_radar.ingestion.run_store import IngestionRunStore


class FakeCollection:
    def __init__(self):
        self.documents = []
        self.indexes = []

    def create_index(self, keys, **kwargs):
        self.indexes.append((keys, kwargs))
        return kwargs.get("name")

    def insert_one(self, document):
        self.documents.append(dict(document))
        return SimpleNamespace(inserted_id=document["runId"])

    def update_one(self, query, update):
        document = next(
            (
                item
                for item in self.documents
                if all(item.get(key) == value for key, value in query.items())
            ),
            None,
        )
        if document is None:
            return SimpleNamespace(matched_count=0)

        document.update(update.get("$set", {}))
        for key, value in update.get("$push", {}).items():
            document.setdefault(key, []).append(value)
        return SimpleNamespace(matched_count=1)


def source():
    return {
        "sourceId": "test-source",
        "pathogenId": "covid19",
        "adapterId": "nextstrain",
    }


class TestIngestionRunStore(unittest.TestCase):
    def setUp(self):
        self.collection = FakeCollection()
        self.store = IngestionRunStore(self.collection)
        self.store.start(
            run_id="run-1",
            source=source(),
            dry_run=True,
            limit=100,
            seed=42,
        )

    def advance_to_prepared(self):
        for stage in IngestionRunStore.STAGES[1:]:
            self.store.update("run-1", stage)

    def test_start_creates_running_record_and_unique_index(self):
        run = self.collection.documents[0]
        self.assertEqual(run["status"], "running")
        self.assertEqual(run["stage"], "started")
        self.assertEqual(run["parameters"], {"limit": 100, "seed": 42})
        self.assertEqual(
            self.collection.indexes[0][1]["name"],
            "unique_ingestion_run_id",
        )

    def test_valid_stage_transitions_are_recorded_in_order(self):
        self.advance_to_prepared()
        run = self.collection.documents[0]
        self.assertEqual(run["stage"], "prepared")
        self.assertEqual(
            [item["stage"] for item in run["stageHistory"]],
            list(IngestionRunStore.STAGES),
        )

    def test_rejects_out_of_order_stage_transition(self):
        with self.assertRaises(RuntimeError):
            self.store.update("run-1", "downloading")
        self.assertEqual(self.collection.documents[0]["stage"], "started")

    def test_rejects_unknown_stage(self):
        with self.assertRaises(ValueError):
            self.store.update("run-1", "made_up_stage")

    def test_update_cannot_overwrite_protected_fields(self):
        with self.assertRaises(ValueError):
            self.store.update("run-1", "policy_validation", {"status": "completed"})
        self.assertEqual(self.collection.documents[0]["status"], "running")

    def test_update_rejects_dotted_protected_field_paths(self):
        for field in ("status.value", "stageHistory.0", "errorMessage.text"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.store.update("run-1", "policy_validation", {field: "tampered"})
        self.assertEqual(self.collection.documents[0]["status"], "running")

    def test_update_rejects_mongodb_operator_field_names(self):
        with self.assertRaises(ValueError):
            self.store.update(
                "run-1", "policy_validation", {"$set": {"status": "completed"}}
            )
        self.assertEqual(self.collection.documents[0]["status"], "running")

    def test_complete_requires_prepared_stage(self):
        with self.assertRaises(RuntimeError):
            self.store.complete("run-1", status="completed")

    def test_complete_records_terminal_status(self):
        self.advance_to_prepared()
        self.store.complete(
            "run-1",
            status="dry_run",
            fields={"recordsPrepared": 10},
        )
        run = self.collection.documents[0]
        self.assertEqual(run["status"], "dry_run")
        self.assertEqual(run["stage"], "finished")
        self.assertEqual(run["recordsPrepared"], 10)
        self.assertIsNotNone(run["completedAt"])

    def test_complete_cannot_overwrite_protected_fields(self):
        self.advance_to_prepared()
        with self.assertRaises(ValueError):
            self.store.complete(
                "run-1",
                status="completed",
                fields={"stage": "started"},
            )
        self.assertEqual(self.collection.documents[0]["status"], "running")

    def test_failed_run_can_be_recorded_from_any_active_stage(self):
        self.store.fail("run-1", OSError("download failed"))
        run = self.collection.documents[0]
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["stage"], "failed")
        self.assertEqual(run["errorType"], "OSError")
        self.assertIn("download failed", run["errorMessage"])

    def test_failure_persists_additional_write_result(self):
        self.store.start(
            run_id="run-write-failure",
            source={
                "sourceId": "source",
                "pathogenId": "covid19",
                "adapterId": "nextstrain",
            },
            dry_run=False,
            limit=10,
            seed=42,
        )
        result = {
            "outcome": "partial",
            "attempted": 2,
            "inserted": 1,
            "failed": 1,
        }
        self.store.fail(
            "run-write-failure",
            RuntimeError("bulk write failed"),
            fields={"writeResult": result},
        )
        document = next(
            item
            for item in self.collection.documents
            if item["runId"] == "run-write-failure"
        )
        self.assertEqual(document["writeResult"], result)
        self.assertEqual(document["status"], "failed")

    def test_terminal_run_cannot_be_updated_again(self):
        self.advance_to_prepared()
        self.store.complete("run-1", status="completed")
        with self.assertRaises(RuntimeError):
            self.store.fail("run-1", RuntimeError("late failure"))

    def test_start_rejects_invalid_run_parameters(self):
        with self.assertRaises(ValueError):
            self.store.start(
                run_id=" ",
                source=source(),
                dry_run=True,
                limit=100,
                seed=42,
            )


if __name__ == "__main__":
    unittest.main()
