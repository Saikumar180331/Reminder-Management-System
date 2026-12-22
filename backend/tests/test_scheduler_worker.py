import os
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch


TEST_ENV = {
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
    "BACKGROUND_SCHEDULER_ENABLED": "false",
}
os.environ.update(TEST_ENV)

from flask import Flask

import models.scheduler_worker as scheduler_worker
import models.scheduler_model as scheduler_model


def scheduler_result(**overrides):
    result = {
        "successfulNotifications": 0,
        "failedNotifications": 0,
        "recoveredNotifications": 0,
        "recoveryCandidates": 0,
        "retryScheduled": 0,
        "skippedReminders": [],
        "batchHasMoreWork": False,
        "batchHasMoreItems": False,
        "batchNextOffset": 0,
    }
    result.update(overrides)
    return result


class StopAfterWait:
    def __init__(self):
        self.waited = False

    def is_set(self):
        return self.waited

    def wait(self, _seconds):
        self.waited = True
        return True


class FakeCursor:
    def __init__(self, acquired):
        self.acquired = acquired
        self.executed = []

    def execute(self, query, params=()):
        self.executed.append((" ".join(query.split()), params))

    def fetchone(self):
        if self.acquired:
            return {"acquired": 1}
        return {"acquired": 0}

    def close(self):
        pass


class FakeConnection:
    def __init__(self, acquired):
        self.fake_cursor = FakeCursor(acquired)
        self.closed = False

    def cursor(self, dictionary=False):
        if not dictionary:
            raise AssertionError("Worker lock queries require dictionary rows.")
        return self.fake_cursor

    def close(self):
        self.closed = True


class SchedulerWorkerTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)

    def test_worker_logs_separate_slack_and_email_stage_durations(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        with (
            patch.object(
                scheduler_worker,
                "run_slack_scheduler",
                return_value=None,
            ),
            patch.object(
                scheduler_worker,
                "run_email_scheduler",
                return_value=None,
            ),
            self.assertLogs(
                "models.scheduler_worker",
                level="INFO",
            ) as logs,
        ):
            worker._run_due_reminders()
        output = "\n".join(logs.output)
        self.assertIn("Automatic Slack stage duration_ms=", output)
        self.assertIn("Automatic email stage duration_ms=", output)

    def test_scheduler_substage_duration_logs_monotonic_milliseconds(self):
        with (
            patch.object(
                scheduler_model,
                "monotonic",
                return_value=10.25,
            ),
            self.assertLogs("models.scheduler_model", level="INFO") as logs,
        ):
            scheduler_model._log_stage_duration("Slack due loading", 10.0)

        self.assertIn("Slack due loading duration_ms=250.", logs.output[0])

    def test_activity_log_persistence_duration_is_logged(self):
        with (
            patch.object(
                scheduler_model,
                "monotonic",
                side_effect=[1.0, 1.012],
            ),
            patch.object(scheduler_model, "record_activity") as record_activity,
            self.assertLogs("models.scheduler_model", level="INFO") as logs,
        ):
            scheduler_model._record_activity_with_duration(
                object(),
                None,
                "Scheduler",
                "Run summary",
                "Details must not be logged.",
            )

        record_activity.assert_called_once()
        self.assertIn("Activity Log persistence duration_ms=12.", logs.output[0])
        self.assertNotIn("Details must not be logged", logs.output[0])

    def test_worker_starts_apscheduler_only_after_acquiring_mysql_lock(self):
        connection = FakeConnection(acquired=True)
        worker = scheduler_worker.SchedulerWorker(self.app)
        fake_scheduler = Mock(running=True)

        def start_scheduler():
            worker.stop_event.set()
            return fake_scheduler

        with patch.object(
            scheduler_worker,
            "get_db_connection",
            return_value=connection,
        ):
            with patch.object(worker, "_start_scheduler", side_effect=start_scheduler):
                worker._run()

        executed_sql = [query for query, _params in connection.fake_cursor.executed]
        self.assertIn("SELECT GET_LOCK(%s, 0) AS acquired", executed_sql[0])
        self.assertIn("SELECT RELEASE_LOCK(%s)", executed_sql[-1])
        fake_scheduler.shutdown.assert_called_once_with(wait=True)
        self.assertTrue(connection.closed)

    def test_worker_does_not_start_scheduler_without_mysql_lock(self):
        connection = FakeConnection(acquired=False)
        worker = scheduler_worker.SchedulerWorker(self.app)
        worker.stop_event = StopAfterWait()

        with patch.object(
            scheduler_worker,
            "get_db_connection",
            return_value=connection,
        ):
            with patch.object(worker, "_start_scheduler") as start_scheduler:
                worker._run()

        start_scheduler.assert_not_called()
        self.assertTrue(connection.closed)

    def test_worker_keeps_application_startup_boundary_across_polls(self):
        startup_at = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
        self.app.config["SCHEDULER_STARTUP_AT_UTC"] = startup_at
        worker = scheduler_worker.SchedulerWorker(self.app)
        responses = [
            scheduler_result(batchHasMoreItems=True, batchNextOffset=100),
            scheduler_result(),
        ]

        with patch.object(
            scheduler_worker,
            "run_email_scheduler",
            side_effect=responses,
        ) as run_email:
            worker._run_scheduler_batches(run_email, "email")

        self.assertIs(worker.startup_at, startup_at)
        self.assertEqual(
            [
                call.kwargs["startup_at"]
                for call in run_email.call_args_list
            ],
            [startup_at, startup_at],
        )

    def test_apscheduler_uses_a_single_coalesced_interval_job(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        fake_scheduler = Mock()
        with patch.object(
            scheduler_worker,
            "BackgroundScheduler",
            return_value=fake_scheduler,
        ) as create_scheduler:
            result = worker._start_scheduler()

        self.assertIs(result, fake_scheduler)
        create_scheduler.assert_called_once_with(
            timezone="UTC",
            job_defaults={"coalesce": True, "max_instances": 1},
        )
        fake_scheduler.add_job.assert_called_once()
        self.assertEqual(
            fake_scheduler.add_job.call_args.kwargs["id"],
            "automatic_slack_reminders",
        )
        self.assertEqual(
            fake_scheduler.add_job.call_args.kwargs["seconds"],
            scheduler_worker.JOB_INTERVAL_SECONDS,
        )
        fake_scheduler.start.assert_called_once_with()

    def test_disabled_slack_still_records_due_processing_without_delivery(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        with (
            patch.object(
                scheduler_worker,
                "run_slack_scheduler",
                return_value=None,
            ) as run_slack,
            patch.object(
                scheduler_worker,
                "run_email_scheduler",
                return_value=scheduler_result(),
            ) as run_email,
        ):
            worker._run_due_reminders()

        run_slack.assert_called_once_with(
            None,
            run_type="automatic",
            include_new_due=True,
            include_retries=True,
            item_offset=0,
            item_batch_size=scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
            startup_at=worker.startup_at,
        )
        run_email.assert_called_once_with(
            None,
            run_type="automatic",
            include_new_due=True,
            include_retries=True,
            item_offset=0,
            item_batch_size=scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
            startup_at=worker.startup_at,
        )

    def test_enabled_worker_runs_without_admin_or_frontend_request(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        expected = scheduler_result(successfulNotifications=1)

        def run_without_request(admin_id, **kwargs):
            from flask import has_request_context

            self.assertFalse(has_request_context())
            self.assertIsNone(admin_id)
            return expected

        with (
            patch.object(
                scheduler_worker,
                "run_slack_scheduler",
                side_effect=run_without_request,
            ) as run_slack,
            patch.object(
                scheduler_worker,
                "run_email_scheduler",
                side_effect=run_without_request,
            ) as run_email,
        ):
            worker._run_due_reminders()

        expected_args = (
            None,
        )
        expected_kwargs = {
            "run_type": "automatic",
            "include_new_due": True,
            "include_retries": True,
            "item_offset": 0,
            "item_batch_size": scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
            "startup_at": worker.startup_at,
        }
        run_slack.assert_called_once_with(*expected_args, **expected_kwargs)
        run_email.assert_called_once_with(*expected_args, **expected_kwargs)

    def test_slack_failure_does_not_prevent_email_scheduler(self):
        worker = scheduler_worker.SchedulerWorker(self.app)

        with (
            patch.object(
                scheduler_worker,
                "run_slack_scheduler",
                side_effect=RuntimeError("Slack failed"),
            ),
            patch.object(
                scheduler_worker,
                "run_email_scheduler",
                return_value=None,
            ) as run_email,
        ):
            worker._run_due_reminders()

        run_email.assert_called_once_with(
            None,
            run_type="automatic",
            include_new_due=True,
            include_retries=True,
            item_offset=0,
            item_batch_size=scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
            startup_at=worker.startup_at,
        )

    def test_email_failure_does_not_prevent_slack_scheduler(self):
        worker = scheduler_worker.SchedulerWorker(self.app)

        with (
            patch.object(
                scheduler_worker,
                "run_slack_scheduler",
                return_value=None,
            ) as run_slack,
            patch.object(
                scheduler_worker,
                "run_email_scheduler",
                side_effect=RuntimeError("Email failed"),
            ),
        ):
            worker._run_due_reminders()

        run_slack.assert_called_once_with(
            None,
            run_type="automatic",
            include_new_due=True,
            include_retries=True,
            item_offset=0,
            item_batch_size=scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
            startup_at=worker.startup_at,
        )

    def test_worker_repeats_full_batches_and_advances_item_pages(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        responses = [
            scheduler_result(
                successfulNotifications=100,
                batchHasMoreWork=True,
                batchHasMoreItems=True,
                batchNextOffset=100,
            ),
            scheduler_result(
                successfulNotifications=1,
                batchHasMoreItems=True,
                batchNextOffset=100,
            ),
            scheduler_result(batchNextOffset=100),
        ]
        with patch.object(
            scheduler_worker,
            "run_email_scheduler",
            side_effect=responses,
        ) as run_email:
            worker._run_scheduler_batches(run_email, "email")

        self.assertEqual(
            [call.kwargs["item_offset"] for call in run_email.call_args_list],
            [0, 0, 100],
        )

    def test_worker_rejects_scheduler_result_missing_required_keys(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        incomplete = scheduler_result()
        del incomplete["successfulNotifications"]

        with self.assertRaisesRegex(
            RuntimeError,
            "missing required fields: successfulNotifications",
        ):
            worker._run_scheduler_batches(
                lambda *_args, **_kwargs: incomplete,
                "email",
            )

    def test_worker_accepts_additional_result_fields_and_zero_counts(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        result = scheduler_result(unexpectedDiagnostic="additional data")

        with self.assertLogs(self.app.logger, level="INFO") as logs:
            worker._run_scheduler_batches(
                lambda *_args, **_kwargs: result,
                "Slack",
            )

        self.assertIn("Automatic Slack run completed", logs.output[0])

    def test_worker_processes_empty_results_for_both_channels(self):
        worker = scheduler_worker.SchedulerWorker(self.app)
        slack_result = scheduler_model._empty_automatic_batch_result(
            "Slack",
            [],
            0,
            scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
        )
        email_result = scheduler_model._empty_automatic_batch_result(
            "Email",
            [],
            0,
            scheduler_worker.AUTOMATIC_ITEM_BATCH_SIZE,
        )
        with (
            patch.object(
                scheduler_worker,
                "run_slack_scheduler",
                return_value=slack_result,
            ) as run_slack,
            patch.object(
                scheduler_worker,
                "run_email_scheduler",
                return_value=email_result,
            ) as run_email,
        ):
            worker._run_due_reminders()

        run_slack.assert_called_once()
        run_email.assert_called_once()


if __name__ == "__main__":
    unittest.main()
