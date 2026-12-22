import atexit
import hashlib
import logging
import os
import threading
import time
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from database import get_db_connection
from models.scheduler_model import (
    AUTOMATIC_ITEM_BATCH_SIZE,
    SCHEDULER_POLL_INTERVAL_SECONDS,
    SlackDeliveryDisabledError,
    run_email_scheduler,
    run_slack_scheduler,
)


logger = logging.getLogger(__name__)
DATABASE_LOCK_SCOPE = hashlib.sha256(
    os.getenv("MYSQL_DATABASE", "").encode("utf-8")
).hexdigest()[:12]
LOCK_NAME = f"rms_slack_scheduler_{DATABASE_LOCK_SCOPE}"
LEADER_RETRY_SECONDS = 10
LOCK_HEARTBEAT_SECONDS = 15
JOB_INTERVAL_SECONDS = SCHEDULER_POLL_INTERVAL_SECONDS
SCHEDULER_RESULT_REQUIRED_FIELDS = (
    "successfulNotifications",
    "failedNotifications",
    "recoveredNotifications",
    "recoveryCandidates",
    "retryScheduled",
    "skippedReminders",
    "batchHasMoreWork",
    "batchHasMoreItems",
    "batchNextOffset",
)


def _validate_scheduler_result(result, channel):
    if not isinstance(result, dict):
        raise RuntimeError(
            f"Automatic {channel} scheduler returned a non-dictionary result."
        )

    missing = [
        field
        for field in SCHEDULER_RESULT_REQUIRED_FIELDS
        if field not in result
    ]
    if missing:
        raise RuntimeError(
            f"Automatic {channel} scheduler result is missing required fields: "
            f"{', '.join(missing)}."
        )

    count_fields = (
        "successfulNotifications",
        "failedNotifications",
        "recoveredNotifications",
        "recoveryCandidates",
        "retryScheduled",
        "batchNextOffset",
    )
    for field in count_fields:
        if type(result[field]) is not int or result[field] < 0:
            raise RuntimeError(
                f"Automatic {channel} scheduler result field {field} "
                "must be a non-negative integer."
            )
    if not isinstance(result["skippedReminders"], list):
        raise RuntimeError(
            f"Automatic {channel} scheduler result field skippedReminders "
            "must be a list."
        )
    for field in ("batchHasMoreWork", "batchHasMoreItems"):
        if type(result[field]) is not bool:
            raise RuntimeError(
                f"Automatic {channel} scheduler result field {field} "
                "must be a boolean."
            )


class SchedulerWorker:
    def __init__(self, app):
        self.app = app
        self.startup_at = app.config.get(
            "SCHEDULER_STARTUP_AT_UTC",
            datetime.now(timezone.utc),
        )
        self.stop_event = threading.Event()
        self.thread = threading.Thread(
            target=self._run,
            name="slack-scheduler-leader",
            daemon=True,
        )

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(timeout=20)

    def _run(self):
        while not self.stop_event.is_set():
            connection = get_db_connection()
            if connection is None:
                self.stop_event.wait(LEADER_RETRY_SECONDS)
                continue

            scheduler = None
            cursor = None
            try:
                cursor = connection.cursor(dictionary=True)
                cursor.execute("SELECT GET_LOCK(%s, 0) AS acquired", (LOCK_NAME,))
                if int(cursor.fetchone()["acquired"] or 0) != 1:
                    self.stop_event.wait(LEADER_RETRY_SECONDS)
                    continue

                logger.info("Automatic Slack scheduler acquired the leader lock.")
                scheduler = self._start_scheduler()
                while not self.stop_event.wait(LOCK_HEARTBEAT_SECONDS):
                    cursor.execute(
                        """
                        SELECT CONNECTION_ID() AS connection_id,
                               IS_USED_LOCK(%s) AS lock_owner
                        """,
                        (LOCK_NAME,),
                    )
                    lock_state = cursor.fetchone()
                    if (
                        lock_state is None
                        or lock_state["lock_owner"] != lock_state["connection_id"]
                    ):
                        logger.error(
                            "Automatic Slack scheduler lost its MySQL leader lock."
                        )
                        break
            except Exception:
                logger.exception("Automatic Slack scheduler worker failed.")
            finally:
                try:
                    if scheduler is not None and scheduler.running:
                        scheduler.shutdown(wait=True)
                except Exception:
                    logger.exception("Automatic Slack scheduler shutdown failed.")
                if cursor is not None:
                    try:
                        cursor.execute("SELECT RELEASE_LOCK(%s)", (LOCK_NAME,))
                    except Exception:
                        logger.warning(
                            "Automatic Slack scheduler could not release its MySQL lock."
                        )
                    try:
                        cursor.close()
                    except Exception:
                        logger.warning("Automatic Slack scheduler cursor close failed.")
                try:
                    connection.close()
                except Exception:
                    logger.warning("Automatic Slack scheduler connection close failed.")

            self.stop_event.wait(LEADER_RETRY_SECONDS)

    def _start_scheduler(self):
        scheduler = BackgroundScheduler(
            timezone="UTC",
            job_defaults={"coalesce": True, "max_instances": 1},
        )
        scheduler.add_job(
            self._run_due_reminders,
            trigger="interval",
            seconds=JOB_INTERVAL_SECONDS,
            id="automatic_slack_reminders",
            next_run_time=datetime.now(timezone.utc),
            misfire_grace_time=JOB_INTERVAL_SECONDS,
            replace_existing=True,
        )
        scheduler.start()
        return scheduler

    def _run_due_reminders(self):
        with self.app.app_context():
            slack_started = time.monotonic()
            try:
                self._run_scheduler_batches(
                    run_slack_scheduler,
                    "Slack",
                )
            except SlackDeliveryDisabledError:
                self.app.logger.info(
                    "Automatic Slack delivery is disabled; continuing with email."
                )
            except Exception:
                self.app.logger.exception("Automatic Slack delivery run failed.")
            finally:
                logger.info(
                    "Automatic Slack stage duration_ms=%d.",
                    int((time.monotonic() - slack_started) * 1000),
                )

            email_started = time.monotonic()
            try:
                self._run_scheduler_batches(
                    run_email_scheduler,
                    "email",
                )
            except Exception:
                self.app.logger.exception("Automatic email delivery run failed.")
            finally:
                logger.info(
                    "Automatic email stage duration_ms=%d.",
                    int((time.monotonic() - email_started) * 1000),
                )

    def _run_scheduler_batches(self, run_scheduler, channel):
        item_offset = 0
        while not self.stop_event.is_set():
            result = run_scheduler(
                None,
                run_type="automatic",
                include_new_due=True,
                include_retries=True,
                item_offset=item_offset,
                item_batch_size=AUTOMATIC_ITEM_BATCH_SIZE,
                startup_at=self.startup_at,
            )
            if result is None:
                return

            _validate_scheduler_result(result, channel)
            self.app.logger.info(
                "Automatic %s run completed: %s sent "
                "(%s recovered from %s candidates), %s failed, "
                "%s retry scheduled, %s skipped.",
                channel,
                result["successfulNotifications"],
                result["recoveredNotifications"],
                result["recoveryCandidates"],
                result["failedNotifications"],
                result["retryScheduled"],
                len(result["skippedReminders"]),
            )
            if result["batchHasMoreWork"]:
                continue
            if not result["batchHasMoreItems"]:
                return
            item_offset = result["batchNextOffset"]


def start_background_scheduler(app):
    existing = app.extensions.get("background_scheduler_worker")
    if existing is not None:
        return existing

    worker = SchedulerWorker(app)
    app.extensions["background_scheduler_worker"] = worker
    worker.start()
    atexit.register(worker.stop)
    return worker


def stop_background_scheduler(app):
    worker = app.extensions.get("background_scheduler_worker")
    if worker is not None:
        worker.stop()
