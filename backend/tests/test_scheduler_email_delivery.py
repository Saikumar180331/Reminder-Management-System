import json
import os
import unittest
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from test_scheduler_slack_delivery import (
    FakeConnection,
    FakeCursor,
    QuerySequenceCursor,
    canonical_reminder_rules,
    due_reminders,
)
import models.scheduler_model as scheduler_model


class EmailFakeCursor(FakeCursor):
    def __init__(self, *, app_email_enabled=1, **kwargs):
        super().__init__(**kwargs)
        self.app_email_enabled = app_email_enabled

    def execute(self, query, params=()):
        super().execute(query, params)
        if "select timezone, reminders_enabled, email_enabled" in " ".join(
            query.lower().split()
        ):
            self.result["email_enabled"] = self.app_email_enabled
        elif "from recipient_email_addresses as rea" in " ".join(
            query.lower().split()
        ):
            self.result = [
                {
                    "recipient_id": candidate["matched_recipient_id"],
                    "email_address": address,
                }
                for candidate in self.retry_candidates
                for address in candidate.get("current_email_addresses", [])
            ]


class CommitRecordingConnection(FakeConnection):
    def __init__(self, cursor):
        super().__init__(cursor)
        self.commits = 0

    def commit(self):
        self.commits += 1


class ConcurrentEmailReservationCursor(EmailFakeCursor):
    def execute(self, query, params=()):
        super().execute(query, params)
        sql = " ".join(query.lower().split())
        if (
            sql.startswith("update reminder_log set scheduler_run_id")
            and "status in ('scheduled', 'skipped')" in sql
        ):
            self.rowcount = 0


class RecipientSelectionCursor:
    def __init__(self, recipient_rows, email_rows):
        self.recipient_rows = recipient_rows
        self.email_rows = email_rows
        self.query = ""
        self.params = ()
        self.query_history = []

    def execute(self, query, params=()):
        self.query = " ".join(query.lower().split())
        self.params = params
        self.query_history.append((self.query, self.params))

    def fetchall(self):
        if "from recipient_email_addresses as rea" in self.query:
            return self.email_rows
        return self.recipient_rows


class UpcomingEmailPreviewCursor:
    def __init__(self, *, app_email_enabled="1"):
        zone = ZoneInfo("America/New_York")
        now = datetime.now(zone).replace(tzinfo=None)
        self.item = {
            "item_record_id": 11,
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "category": "Certificate",
            "company_id": 3,
            "company_name": "Example Company",
            "employee_id": None,
            "expiry_date": scheduler_model._add_months(now, 7),
            "employee_name": None,
            "employee_email": None,
            "recipient_id": None,
            "recipient_status": None,
            "recipient_email_enabled": None,
            "sms_enabled": None,
            "slack_recipient_id": None,
            "slack_recipient_status": None,
            "slack_recipient_enabled": None,
            "slack_channel": None,
            "stop_all_messages": 0,
            "app_email_enabled": app_email_enabled,
            "reminders_enabled": 1,
        }
        self.rules = canonical_reminder_rules()
        self.result = None

    def execute(self, query, params=()):
        sql = " ".join(query.lower().split())
        if "from application_settings" in sql:
            self.result = {
                "timezone": "America/New_York",
                "reminders_enabled": 1,
            }
        elif "from reminder_rules" in sql:
            self.result = self.rules
        elif "from items as i" in sql:
            self.result = [self.item.copy()]
        elif "from item_reminder_settings" in sql:
            self.result = [{
                "item_record_id": 11,
                "reminder_time": None,
                "email_enabled": 1,
                "slack_enabled": 0,
            }]
        elif "from item_reminder_rules as selected" in sql:
            self.result = [{
                "item_record_id": 11,
                "reminder_rule_id": 3,
            }]
        elif "from item_reminder_recipients as selected" in sql:
            self.result = [{
                "email_recipient_id": 19,
                "company_id": 3,
                "item_record_id": 11,
                "email_recipient_status": "active",
                "email_recipient_enabled": 1,
                "email_recipient_employee_id": None,
            }]
        elif "from item_reminder_recipients" in sql:
            self.result = [{
                "item_record_id": 11,
                "recipient_id": 19,
            }]
        elif "from recipients" in sql and "where (company_id = %s" in sql:
            self.result = [{
                "email_recipient_id": 19,
                "company_id": 3,
                "item_record_id": 11,
                "email_recipient_status": "active",
                "email_recipient_enabled": 1,
                "email_recipient_employee_id": None,
            }]
        elif "from recipient_email_addresses as rea" in sql:
            self.result = [{
                "recipient_id": 19,
                "email_address": "recipient@example.com",
            }]
        elif "from notification_templates" in sql:
            self.result = [
                {"channel": "email", "enabled": "1"},
                {"channel": "slack", "enabled": 0},
                {"channel": "sms", "enabled": 0},
            ]
        else:
            raise AssertionError(f"Unexpected preview query: {sql}")

    def fetchone(self):
        return self.result

    def fetchall(self):
        return self.result

    def close(self):
        pass


class UpcomingEmailPreviewConnection:
    def __init__(self, cursor):
        self.preview_cursor = cursor

    def cursor(self, dictionary=False):
        return self.preview_cursor

    def close(self):
        pass


class EmailSchedulerDeliveryTests(unittest.TestCase):
    def setUp(self):
        configuration_patch = patch.object(
            scheduler_model,
            "_get_item_configuration_delivery_error",
            return_value=None,
        )
        configuration_patch.start()
        self.addCleanup(configuration_patch.stop)
        catch_up_env = patch.dict(
            os.environ,
            {
                "EMAIL_CATCH_UP_WINDOW_MINUTES": "1440",
                "EMAIL_ENABLED": "false",
            },
        )
        catch_up_env.start()
        self.addCleanup(catch_up_env.stop)
        self.now = datetime(
            2026,
            12,
            1,
            9,
            0,
            1,
            tzinfo=ZoneInfo("America/New_York"),
        )
        self.items, self.rules, self.templates, self.due = due_reminders(
            expiry_date=datetime(2026, 12, 1, 9, 0, 1),
        )
        self.items[0].update({
            "email_recipient_id": 19,
            "email_recipient_email": "recipient@example.com",
            "email_recipient_addresses": ["recipient@example.com"],
            "email_recipient_status": "active",
            "email_recipient_enabled": True,
            "email_recipient_employee_id": None,
            "employee_email": "employee@example.com",
            "created_at_timestamp": datetime(
                2026,
                11,
                1,
                9,
                0,
                tzinfo=ZoneInfo("America/New_York"),
            ).timestamp(),
        })
        self.templates["email"] = {
            "enabled": True,
            "subject": "{{item_name}} expiry reminder",
            "body": "Dear Team,\n{{company_name}}: {{item_name}} {{expiry_date}}",
        }

    def test_terminal_daily_skip_is_separate_from_successful_history(self):
        item = dict(self.items[0])
        item["expiry_date"] = datetime(2026, 12, 4, 9, 0, 1)
        daily_rule = {
            "id": 3,
            "rule_code": "DAILY",
            "name": "Daily",
            "interval_unit": "days",
            "interval_value": 1,
        }
        due_items = []
        for day in (1, 2):
            daily_item = dict(item)
            daily_item["_scheduled_at"] = datetime(2026, 12, day, 9, 0)
            due_items.append((daily_item, daily_rule))
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "rule_code": "DAILY",
            "channel": "email",
            "status": "skipped",
            "error_message": scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
            "retry_count": 0,
            "attempt_records": [],
        }

        with patch.object(
            scheduler_model,
            "_record_email_processing_status",
            wraps=scheduler_model._record_email_processing_status,
        ) as record_status:
            result, _cursor, _connection, send = self.run_email_scheduler(
                items=[item],
                due=due_items,
                existing=existing,
                now=datetime(
                    2026, 12, 2, 9, 0,
                    tzinfo=ZoneInfo("America/New_York"),
                ),
                startup_at=datetime(
                    2026, 12, 2, 8, 0,
                    tzinfo=ZoneInfo("America/New_York"),
                ),
            )

        record_status.assert_called()
        self.assertEqual(result["successfulNotifications"], 1)
        send.assert_called_once()

    def test_status_and_retry_queries_scope_cycles_and_latest_attempts(self):
        cursor = EmailFakeCursor()

        scheduler_model._get_existing_email_reminder_statuses(
            cursor,
            self.due,
        )
        status_query = cursor.queries[-1]
        self.assertIn(
            "rl.scheduled_date",
            status_query,
        )
        self.assertIn(
            "rl.sent_at",
            status_query,
        )

        scheduler_model._get_email_retry_candidates(cursor)
        retry_query = " ".join(cursor.queries[-1].lower().split())
        self.assertIn(
            "select attempts.reminder_log_id, max(attempts.attempt_number) "
            "as attempt_number",
            retry_query,
        )
        self.assertIn(
            "where candidate_log.channel = 'email' "
            "and candidate_log.status = 'retrying'",
            retry_query,
        )
        self.assertIn("group by attempts.reminder_log_id", retry_query)
        self.assertIn(
            "latest.attempt_number = latest_attempt.attempt_number",
            retry_query,
        )
        self.assertNotIn(
            "latest.attempt_number = ( select max(",
            retry_query,
        )

        scheduler_model._recover_stale_pending_email_reminders(
            cursor,
            datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
        )
        recovery_query = " ".join(cursor.queries[-1].lower().split())
        self.assertIn(
            "where candidate_log.channel = 'email' "
            "and candidate_log.status = 'pending'",
            recovery_query,
        )
        self.assertIn(
            "candidate_run.run_type = 'automatic' "
            "and candidate_run.status = 'running'",
            recovery_query,
        )
        self.assertIn("group by attempts.reminder_log_id", recovery_query)
        self.assertIn(
            "latest.attempt_number = latest_attempt.attempt_number",
            recovery_query,
        )
        self.assertNotIn(
            "latest.attempt_number = ( select max(",
            recovery_query,
        )

    def test_email_scheduler_logs_substage_durations(self):
        with self.assertLogs("models.scheduler_model", level="INFO") as logs:
            self.run_email_scheduler()

        output = "\n".join(logs.output)
        for stage in (
            "Email due loading duration_ms=",
            "Email reminder filtering duration_ms=",
            "Email reservation/claim duration_ms=",
            "Brevo API delivery duration_ms=",
            "Activity Log persistence duration_ms=",
        ):
            self.assertIn(stage, output)

    def test_creation_eligibility_compares_full_datetime_across_dst(self):
        zone = ZoneInfo("America/New_York")
        created_at = datetime(2026, 12, 21, 17, 2, tzinfo=zone)
        item = {"created_at_timestamp": created_at.timestamp()}

        self.assertTrue(scheduler_model._is_scheduled_before_item_creation(
            item,
            datetime(2026, 12, 21, 9, 0),
            "America/New_York",
        ))
        self.assertTrue(scheduler_model._is_scheduled_before_item_creation(
            item,
            datetime(2026, 12, 20, 23, 59),
            "America/New_York",
        ))
        self.assertFalse(scheduler_model._is_scheduled_before_item_creation(
            item,
            datetime(2026, 12, 21, 17, 2),
            "America/New_York",
        ))
        self.assertFalse(scheduler_model._is_scheduled_before_item_creation(
            item,
            datetime(2026, 12, 21, 17, 3),
            "America/New_York",
        ))

        fallback_creation = datetime(
            2026, 11, 1, 1, 30, tzinfo=zone, fold=1
        )
        fallback_item = {
            "created_at_timestamp": fallback_creation.timestamp(),
        }
        scheduled_first_fold = datetime(
            2026, 11, 1, 1, 45, tzinfo=zone, fold=0
        )
        self.assertTrue(scheduler_model._is_scheduled_before_item_creation(
            fallback_item,
            scheduled_first_fold,
            "America/New_York",
        ))

    def test_startup_eligibility_compares_instants_across_dst(self):
        startup_at = datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc)

        self.assertTrue(scheduler_model._is_scheduled_before_startup(
            datetime(2026, 3, 8, 1, 59),
            startup_at,
            "America/New_York",
        ))
        self.assertFalse(scheduler_model._is_scheduled_before_startup(
            datetime(2026, 3, 8, 3, 0),
            startup_at,
            "America/New_York",
        ))
        self.assertFalse(scheduler_model._is_scheduled_before_startup(
            startup_at,
            startup_at,
            "America/New_York",
        ))

    def test_schedule_change_eligibility_compares_dst_instants(self):
        zone = ZoneInfo("America/New_York")
        changed_at = datetime(
            2026, 11, 1, 1, 30, tzinfo=zone, fold=1
        )
        item = {
            "created_at_timestamp": datetime(
                2026, 1, 1, tzinfo=zone
            ).timestamp(),
            "expiry_schedule_changed_timestamp": changed_at.timestamp(),
        }

        self.assertTrue(
            scheduler_model._is_scheduled_before_item_schedule_established(
                item,
                datetime(2026, 11, 1, 1, 45, tzinfo=zone, fold=0),
                "America/New_York",
            )
        )
        self.assertFalse(
            scheduler_model._is_scheduled_before_item_schedule_established(
                item,
                datetime(2026, 11, 1, 1, 45, tzinfo=zone, fold=1),
                "America/New_York",
            )
        )

    def test_precreation_reminder_is_not_persisted_for_email(self):
        zone = ZoneInfo("America/New_York")
        item = dict(self.items[0])
        item.update({
            "expiry_date": datetime(2026, 12, 21, 20, 0),
            "_scheduled_at": datetime(2026, 12, 21, 9, 0),
            "created_at_timestamp": datetime(
                2026, 12, 21, 17, 2, tzinfo=zone
            ).timestamp(),
        })
        rule = self.rules[0]
        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            now=datetime(2026, 12, 21, 17, 3, tzinfo=zone),
        )

        self.assertEqual(cursor.records_created, [])
        self.assertIsNone(result)
        send.assert_not_called()

    def test_prestartup_due_email_is_permanently_skipped(self):
        zone = ZoneInfo("America/New_York")
        startup_at = datetime(2026, 12, 1, 9, 0, 2, tzinfo=zone)
        result, cursor, _connection, send = self.run_email_scheduler(
            now=datetime(2026, 12, 1, 9, 0, 1, tzinfo=zone),
            startup_at=startup_at,
        )

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertEqual(
            cursor.records_created[0]["error_message"],
            scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_prestartup_email_retry_is_not_reactivated(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, _connection, send, existing = self.run_email_retry(
            ["recipient@example.com"],
            ["recipient@example.com"],
            startup_at=datetime(2026, 12, 1, 9, 0, 1, tzinfo=zone),
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(
            existing["error_message"],
            scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_schedule_change_after_retry_lookup_blocks_email_before_provider(self):
        zone = ZoneInfo("America/New_York")
        result, cursor, _connection, send, existing = self.run_email_retry(
            ["recipient@example.com"],
            ["recipient@example.com"],
            created_at_timestamp=datetime(
                2025, 1, 1, tzinfo=zone
            ).timestamp(),
            expiry_schedule_changed_timestamp=datetime(
                2026, 12, 1, 8, 0, tzinfo=zone
            ).timestamp(),
            latest_item_state={
                "expiry_schedule_changed_timestamp": datetime(
                    2026, 12, 1, 9, 30, tzinfo=zone
                ).timestamp(),
            },
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertTrue(any(
            "from items as i" in query
            and "expiry_schedule_changed_timestamp" in query
            for query in cursor.queries
        ))
        send.assert_not_called()

    def test_reminder_before_expiry_schedule_change_is_not_persisted_for_email(self):
        zone = ZoneInfo("America/New_York")
        item = dict(self.items[0])
        item.update({
            "expiry_date": datetime(2026, 12, 31, 9, 0, 1),
            "_scheduled_at": datetime(2026, 12, 22, 9, 0),
            "expiry_schedule_changed_timestamp": datetime(
                2026, 12, 22, 10, 30, tzinfo=zone
            ).timestamp(),
        })
        rule = dict(self.rules[0], rule_code="DAILY", interval_value=1)
        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            now=datetime(2026, 12, 22, 11, 0, tzinfo=zone),
        )

        self.assertEqual(cursor.records_created, [])
        self.assertIsNone(result)
        send.assert_not_called()

    def test_schedule_change_after_due_lookup_blocks_email_before_provider(self):
        zone = ZoneInfo("America/New_York")
        item = dict(self.items[0])
        item.update({
            "expiry_date": datetime(2026, 12, 31, 9, 0, 1),
            "_scheduled_at": datetime(2026, 12, 22, 9, 0),
            "expiry_schedule_changed_timestamp": datetime(
                2026, 12, 21, 10, 0, tzinfo=zone
            ).timestamp(),
        })
        rule = dict(self.rules[0], rule_code="DAILY", interval_value=1)
        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            now=datetime(2026, 12, 22, 11, 0, tzinfo=zone),
            latest_item_state={
                "expiry_schedule_changed_timestamp": datetime(
                    2026, 12, 22, 10, 30, tzinfo=zone
                ).timestamp(),
            },
        )

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertTrue(any(
            "from items as i" in query
            and "expiry_schedule_changed_timestamp" in query
            for query in cursor.queries
        ))
        send.assert_not_called()

    def test_email_delivers_next_daily_reminder_after_schedule_change(self):
        zone = ZoneInfo("America/New_York")
        item = dict(self.items[0])
        item.update({
            "expiry_date": datetime(2026, 12, 31, 9, 0, 1),
            "_scheduled_at": datetime(2026, 12, 23, 9, 0),
            "expiry_schedule_changed_timestamp": datetime(
                2026, 12, 22, 10, 30, tzinfo=zone
            ).timestamp(),
        })
        rule = dict(self.rules[0], rule_code="DAILY", interval_value=1)
        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            now=datetime(2026, 12, 23, 10, 0, tzinfo=zone),
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "sent")
        send.assert_called_once()

    def test_precreation_email_retry_is_terminal(self):
        zone = ZoneInfo("America/New_York")
        created_at_timestamp = datetime(
            2026, 12, 1, 9, 30, tzinfo=zone
        ).timestamp()
        result, cursor, _connection, send, existing = self.run_email_retry(
            ["recipient@example.com"],
            ["recipient@example.com"],
            created_at_timestamp=created_at_timestamp,
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertIn("before the item was created", existing["error_message"])
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_email_retry_before_expiry_schedule_change_is_terminal(self):
        zone = ZoneInfo("America/New_York")
        result, _cursor, _connection, send, existing = self.run_email_retry(
            ["recipient@example.com"],
            ["recipient@example.com"],
            expiry_schedule_changed_timestamp=datetime(
                2026, 12, 1, 9, 30, tzinfo=zone
            ).timestamp(),
        )

        self.assertEqual(existing["status"], "skipped")
        self.assertIn(
            "expiry schedule was last changed",
            existing["error_message"],
        )
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_precreation_skip_is_terminal_to_automatic_recovery(self):
        zone = ZoneInfo("America/New_York")
        created_at = datetime(2026, 12, 20, 17, 2, tzinfo=zone)
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "created_at_timestamp": created_at.timestamp(),
            "expiry_schedule_changed_timestamp": datetime(
                2026, 12, 21, 10, 0, tzinfo=zone
            ).timestamp(),
            "_scheduled_at": datetime(2026, 12, 21, 9, 0),
        }
        rule = {
            "id": 3,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        key = scheduler_model._reminder_status_key(item, rule)
        existing = {
            key: {
                "status": "skipped",
                "attempt_count": 0,
                "error_message": (
                    scheduler_model.PRE_CREATION_REMINDER_SKIP_REASON
                ),
            }
        }

        slack_current, slack_missed = (
            scheduler_model._partition_automatic_due_reminders(
                [(item, rule)],
                datetime(2026, 12, 21, 18, 0, tzinfo=zone),
                existing,
                "America/New_York",
                timedelta(days=1),
            )
        )
        email_current, email_missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                [(item, rule)],
                datetime(2026, 12, 21, 18, 0, tzinfo=zone),
                existing,
                "America/New_York",
                timedelta(days=1),
            )
        )

        self.assertEqual((slack_current, slack_missed), ([], []))
        self.assertEqual((email_current, email_missed), ([], []))
        self.assertTrue(scheduler_model._is_terminal_skipped_reminder(
            existing[key]
        ))

    def run_email_scheduler(
        self,
        *,
        items=None,
        due=None,
        app_email_enabled=1,
        existing=None,
        retry_candidates=None,
        stale_pending=None,
        send_result=None,
        run_type="automatic",
        now=None,
        latest_item_state=None,
        item_offset=0,
        item_batch_size=None,
        startup_at=None,
    ):
        cursor = EmailFakeCursor(
            app_email_enabled=app_email_enabled,
            existing=existing,
            retry_candidates=retry_candidates,
            stale_pending=stale_pending,
        )
        connection = CommitRecordingConnection(cursor)
        selected_items = self.items if items is None else items
        selected_due = self.due if due is None else due
        latest_items = list(selected_items)
        latest_items.extend(retry_candidates or [])
        for item in latest_items:
            cursor.latest_item_states[item["item_record_id"]] = {
                "expiry_date": item.get("expiry_date"),
                "created_at_timestamp": item.get("created_at_timestamp"),
                "expiry_schedule_changed_timestamp": item.get(
                    "expiry_schedule_changed_timestamp"
                ),
            }
        if latest_item_state is not None:
            cursor.latest_item_states[11].update(latest_item_state)
        with (
            patch.object(
                scheduler_model,
                "get_email_configuration",
                return_value=SimpleNamespace(enabled=True),
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_configured",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_enabled",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(
                    selected_items,
                    self.rules,
                    self.templates,
                    selected_due,
                ),
            ) as due_query,
            patch.object(
                scheduler_model,
                "send_email_message",
                side_effect=lambda recipient, *_args: send_result
                if send_result is not None
                else {
                    "success": True,
                    "error": None,
                    "provider_message_id": None,
                    "channel": "email",
                    "delivered_addresses": recipient["email_addresses"],
                    "failed_addresses": [],
                },
            ) as send,
        ):
            result = scheduler_model.run_email_scheduler(
                None,
                now=self.now if now is None else now,
                run_type=run_type,
                item_offset=item_offset,
                item_batch_size=item_batch_size,
                startup_at=startup_at,
            )
        self.assertEqual(
            due_query.call_args.kwargs["execution_time"],
            time(9, 0),
        )
        return result, cursor, connection, send

    def test_empty_automatic_batch_returns_complete_worker_result(self):
        result, _cursor, _connection, send = self.run_email_scheduler(
            items=self.items,
            due=[],
            item_batch_size=100,
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["failedNotifications"], 0)
        self.assertEqual(result["recoveredNotifications"], 0)
        self.assertEqual(result["recoveryCandidates"], 0)
        self.assertEqual(result["retryScheduled"], 0)
        self.assertEqual(result["skippedReminders"], [])
        self.assertFalse(result["batchHasMoreItems"])
        self.assertEqual(result["batchNextOffset"], len(self.items))
        send.assert_not_called()

    def test_existing_historical_skip_is_left_unchanged(self):
        zone = ZoneInfo("America/New_York")
        item = dict(self.items[0])
        item.update({
            "expiry_date": datetime(2026, 12, 31, 9, 0),
            "_scheduled_at": datetime(2026, 12, 21, 9, 0),
            "created_at_timestamp": datetime(
                2026, 12, 21, 17, 2, tzinfo=zone
            ).timestamp(),
        })
        rule = dict(self.rules[0], rule_code="DAILY", interval_value=1)
        existing = {
            "id": 42,
            "item_record_id": item["item_record_id"],
            "reminder_rule_id": rule["id"],
            "renewal_cycle_id": item["renewal_cycle_id"],
            "rule_code": "DAILY",
            "channel": "email",
            "scheduled_date": date(2026, 12, 21),
            "status": "skipped",
            "retry_count": 0,
            "error_message": scheduler_model.PRE_CREATION_REMINDER_SKIP_REASON,
        }

        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            existing=existing,
            now=datetime(2026, 12, 22, 9, 0, tzinfo=zone),
            item_batch_size=100,
        )

        self.assertEqual(result["remindersFound"], 0)
        self.assertEqual(result["skippedReminders"], [])
        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(cursor.records_created, [])
        send.assert_not_called()

    def run_email_retry(
        self,
        email_addresses,
        pending_email_addresses,
        *,
        send_result=None,
        snapshot_company_id=3,
        created_at_timestamp=None,
        expiry_schedule_changed_timestamp=None,
        latest_item_state=None,
        startup_at=None,
    ):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "retrying",
            "retry_count": 1,
        }
        snapshot = {
            "subject": "Original subject",
            "text_body": "Original body",
        }
        if pending_email_addresses is not None:
            snapshot["pending_email_addresses"] = pending_email_addresses
            snapshot["company_id"] = snapshot_company_id
        candidate = {
            "reminder_log_id": 42,
            "item_record_id": 11,
            "employee_id": None,
            "matched_recipient_id": 19,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(9, 0),
            "created_at_timestamp": created_at_timestamp,
            "expiry_schedule_changed_timestamp": (
                expiry_schedule_changed_timestamp
            ),
            "timezone_snapshot": "America/New_York",
            "retry_count": 1,
            "message_snapshot": json.dumps(snapshot),
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "current_cycle_id": "cycle-1",
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "company_id": 3,
            "company_name": "Example Company",
            "expiry_date": datetime(2026, 12, 1, 10, 0),
            "rule_name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
            "current_email_addresses": email_addresses,
            "recipient_status": "active",
            "recipient_email_enabled": 1,
        }
        return self.run_email_scheduler(
            due=[],
            existing=existing,
            retry_candidates=[candidate],
            send_result=send_result,
            latest_item_state=latest_item_state,
            startup_at=startup_at,
        ) + (existing,)

    @staticmethod
    def reminder_rules():
        return [
            {
                "id": index,
                "rule_code": rule_code,
                "name": name,
                "interval_unit": unit,
                "interval_value": value,
            }
            for index, (rule_code, name, unit, value) in enumerate((
                ("3_MONTHS", "3 Months Before", "months", 3),
                ("2_MONTHS", "2 Months Before", "months", 2),
                ("1_MONTH", "1 Month Before", "months", 1),
                ("DAILY", "Daily Reminder", "days", 1),
                ("EXPIRY_DAY", "On Expiry Date", "days", 0),
            ), start=1)
        ]

    def due_for_item(self, *, expiry_date, created_at, now):
        item = {
            "item_record_id": 11,
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "expiry_date": expiry_date,
            "created_at_timestamp": created_at.timestamp(),
        }
        rules = self.reminder_rules()
        cursor = QuerySequenceCursor([
            [item],
            [{"channel": "email", "enabled": 1, "subject": "", "body": ""}],
        ])
        due = scheduler_model._get_due_reminders(
            cursor,
            now.replace(tzinfo=None),
            "America/New_York",
        )[3]
        return scheduler_model._filter_email_due_reminders(
            due,
            {},
            "America/New_York",
            now.replace(tzinfo=None),
        )

    def test_item_expired_before_current_time_generates_no_expiry_rule(self):
        zone = ZoneInfo("America/New_York")
        expiry = datetime(2026, 12, 11, 17, 48, 2)
        created_at = datetime(2026, 12, 11, 17, 48, 3, tzinfo=zone)

        due = self.due_for_item(
            expiry_date=expiry,
            created_at=created_at,
            now=created_at,
        )

        codes = [rule["rule_code"] for _, rule in due]
        self.assertEqual(codes, [])

    def test_due_and_retry_queries_load_expiry_schedule_change_timestamp(self):
        item = {
            "item_record_id": 11,
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "expiry_date": datetime(2027, 1, 1, 9, 0),
            "created_at_timestamp": datetime(
                2026, 1, 1, tzinfo=ZoneInfo("America/New_York")
            ).timestamp(),
        }
        rules = self.reminder_rules()
        due_cursor = QuerySequenceCursor([
            [item],
            [{"channel": "email", "enabled": 1, "subject": "", "body": ""}],
        ])
        scheduler_model._get_due_reminders(
            due_cursor,
            datetime(2026, 12, 1, 9, 0),
            "America/New_York",
            include_email_recipients=False,
        )
        item_query = next(
            query for query in due_cursor.queries if "from items as i" in query
        )
        self.assertIn("expiry_schedule_changed_timestamp", item_query)
        self.assertIn("json_contains_path", item_query)
        self.assertIn(
            "max(unix_timestamp(schedule_change.created_at))",
            item_query,
        )

        retry_cursor = QuerySequenceCursor([[]])
        scheduler_model._get_email_retry_candidates(retry_cursor)
        self.assertIn(
            "expiry_schedule_changed_timestamp",
            retry_cursor.queries[0],
        )

    def test_expiry_datetime_delivers_expiry_rule_at_exact_instant(self):
        item = dict(self.items[0])
        item["expiry_date"] = datetime(2026, 12, 1, 9, 0)
        item["created_at_timestamp"] = datetime(
            2026,
            1,
            1,
            tzinfo=ZoneInfo("America/New_York"),
        ).timestamp()
        self.templates["email"]["subject"] = (
            "Subject: {reminder_interval}"
        )
        self.templates["email"]["body"] = "Reminder: {reminder_interval}"
        rules = self.reminder_rules()
        due = [
            (item, rule)
            for rule in rules
            if scheduler_model._scheduled_datetime(
                item["expiry_date"],
                rule["interval_unit"],
                rule["interval_value"],
            ) <= self.now.replace(tzinfo=None)
        ]

        for run_type in ("manual", "automatic"):
            with self.subTest(run_type=run_type):
                result, cursor, _connection, send = self.run_email_scheduler(
                    items=[item],
                    due=due,
                    run_type=run_type,
                )

                self.assertIsNotNone(result)
                self.assertEqual(result["successfulNotifications"], 1)
                self.assertEqual(send.call_count, 1)

    def test_item_added_one_day_before_expiry_generates_expiry_rule_not_daily(self):
        zone = ZoneInfo("America/New_York")
        now = datetime(2026, 12, 10, 9, 0, tzinfo=zone)

        due = self.due_for_item(
            expiry_date=datetime(2026, 12, 11, 9, 0),
            created_at=now,
            now=now,
        )

        codes = [rule["rule_code"] for _, rule in due]
        self.assertIn("DAILY", codes)
        self.assertNotIn("EXPIRY_DAY", codes)

    def test_item_created_before_daily_reminder_time_keeps_occurrence_eligible(self):
        zone = ZoneInfo("America/New_York")
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2027, 3, 26, 9, 0),
            "created_at_timestamp": datetime(
                2027, 3, 23, 8, 0, tzinfo=zone
            ).timestamp(),
        }
        daily_rule = next(
            rule for rule in self.reminder_rules()
            if rule["rule_code"] == "DAILY"
        )

        due = scheduler_model._expand_due_reminders(
            [item],
            [daily_rule],
            datetime(2027, 3, 23, 9, 0, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )

        self.assertEqual(
            [scheduler_model._scheduled_datetime_for(*entry) for entry in due],
            [datetime(2027, 3, 23, 9, 0)],
        )

    def test_item_added_fourteen_days_before_expiry_generates_daily_rule(self):
        zone = ZoneInfo("America/New_York")
        now = datetime(2026, 12, 1, 9, 0, tzinfo=zone)

        due = self.due_for_item(
            expiry_date=datetime(2026, 12, 15, 9, 0),
            created_at=now,
            now=now,
        )

        daily_codes = [rule["rule_code"] for _, rule in due if rule["rule_code"] == "DAILY"]
        self.assertEqual(set(daily_codes), {"DAILY"})

    def test_historical_occurrences_are_filtered_but_future_daily_and_expiry_remain(self):
        zone = ZoneInfo("America/New_York")
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2027, 3, 26, 9, 0),
            "created_at_timestamp": datetime(
                2027, 3, 23, 10, 23, tzinfo=zone
            ).timestamp(),
        }
        rules = self.reminder_rules()

        historical = scheduler_model._expand_due_reminders(
            [item],
            rules,
            datetime(2027, 3, 23, 10, 23, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(historical, [])

        future_daily = scheduler_model._expand_due_reminders(
            [item],
            rules,
            datetime(2027, 3, 24, 9, 0, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(
            [
                (rule["rule_code"], scheduler_model._scheduled_datetime_for(
                    candidate,
                    rule,
                ))
                for candidate, rule in future_daily
            ],
            [("DAILY", datetime(2027, 3, 24, 9, 0))],
        )

        expiry_day = scheduler_model._expand_due_reminders(
            [item],
            rules,
            datetime(2027, 3, 26, 9, 0, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(
            [rule["rule_code"] for _, rule in expiry_day],
            ["EXPIRY_DAY"],
        )

    def test_reported_daily_example_skips_december_23_and_keeps_expiry_occurrence(self):
        zone = ZoneInfo("America/New_York")
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2026, 12, 24, 9, 0),
            "created_at_timestamp": datetime(
                2026, 12, 23, 10, 23, tzinfo=zone
            ).timestamp(),
        }
        rules = self.reminder_rules()

        created_day = scheduler_model._expand_due_reminders(
            [item],
            rules,
            datetime(2026, 12, 23, 10, 23, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(created_day, [])

        expiry_day = scheduler_model._expand_due_reminders(
            [item],
            rules,
            datetime(2026, 12, 24, 9, 0, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(
            [rule["rule_code"] for _, rule in expiry_day],
            ["EXPIRY_DAY"],
        )

    def test_daily_occurrence_before_latest_schedule_change_is_not_generated(self):
        zone = ZoneInfo("America/New_York")
        item = {
            "item_record_id": 11,
            "expiry_date": datetime(2027, 3, 26, 9, 0),
            "created_at_timestamp": datetime(
                2027, 1, 1, tzinfo=zone
            ).timestamp(),
            "expiry_schedule_changed_timestamp": datetime(
                2027, 3, 23, 10, 30, tzinfo=zone
            ).timestamp(),
        }
        daily_rule = next(
            rule for rule in self.reminder_rules()
            if rule["rule_code"] == "DAILY"
        )

        due = scheduler_model._expand_due_reminders(
            [item],
            [daily_rule],
            datetime(2027, 3, 23, 10, 31, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(due, [])

        next_day = scheduler_model._expand_due_reminders(
            [item],
            [daily_rule],
            datetime(2027, 3, 24, 9, 0, tzinfo=zone),
            "America/New_York",
            time(9, 0),
        )
        self.assertEqual(
            [scheduler_model._scheduled_datetime_for(*entry) for entry in next_day],
            [datetime(2027, 3, 24, 9, 0)],
        )

    def test_item_added_several_months_before_expiry_keeps_future_rules_eligible(self):
        zone = ZoneInfo("America/New_York")
        now = datetime(2026, 12, 1, 9, 0, tzinfo=zone)
        expiry = scheduler_model._add_months(now, 4).replace(tzinfo=None)
        created_at_timestamp = now.timestamp()
        item = {
            "item_record_id": 11,
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "expiry_date": expiry,
            "created_at_timestamp": created_at_timestamp,
        }
        rules = self.reminder_rules()
        eligible = [
            rule["rule_code"]
            for rule in rules
            if scheduler_model._is_rule_scheduled_after_item_creation(
                item,
                rule,
                "America/New_York",
            )
        ]

        self.assertEqual(
            eligible,
            [
                "3_MONTHS",
                "2_MONTHS",
                "1_MONTH",
                "DAILY",
                "EXPIRY_DAY",
            ],
        )

    def test_new_york_dst_boundary_preserves_expiry_datetime_milliseconds(self):
        zone = ZoneInfo("America/New_York")
        now = datetime(2026, 3, 8, 3, 0, 0, 500000, tzinfo=zone)
        created_at = datetime(2026, 3, 8, 3, 0, tzinfo=zone)
        due = self.due_for_item(
            expiry_date=now.replace(tzinfo=None),
            created_at=created_at,
            now=now,
        )

        self.assertEqual([rule["rule_code"] for _, rule in due], ["EXPIRY_DAY"])
        self.assertEqual(
            scheduler_model._scheduled_datetime(
                datetime(2026, 3, 8, 3, 0, 0, 500000),
                "days",
                0,
            ),
            datetime(2026, 3, 8, 3, 0, 0, 500000),
        )

    def test_scheduler_passes_each_selected_rule_as_email_interval(self):
        for rule in self.reminder_rules():
            with self.subTest(rule=rule["rule_code"]):
                item = dict(self.items[0])
                if rule["interval_unit"] == "months":
                    item["expiry_date"] = scheduler_model._add_months(
                        self.now.replace(tzinfo=None),
                        rule["interval_value"],
                    )
                else:
                    item["expiry_date"] = (
                        self.now.replace(tzinfo=None)
                        + timedelta(days=rule["interval_value"])
                    )
                item.update({
                    "email_recipient_id": 19,
                    "email_recipient_email": "recipient@example.com",
                    "email_recipient_addresses": ["recipient@example.com"],
                    "email_recipient_status": "active",
                    "email_recipient_enabled": True,
                    "email_recipient_employee_id": None,
                })
                self.templates["email"]["subject"] = (
                    "Subject: {reminder_interval}"
                )
                self.templates["email"]["body"] = (
                    "Body: {reminder_interval}"
                )
                _result, _cursor, _connection, send = self.run_email_scheduler(
                    items=[item],
                    due=[(item, rule)],
                )

                subject = send.call_args.args[1]
                text_body = send.call_args.args[2]
                expected_interval = rule["name"]
                if rule["rule_code"] == "DAILY":
                    expected_interval = "Before 1 Day"
                self.assertEqual(subject, f"Subject: {expected_interval}")
                self.assertEqual(text_body, f"Body: {expected_interval}")
                self.assertNotIn(
                    "{reminder_interval}",
                    subject + text_body + send.call_args.args[3],
                )

    def test_success_reserves_before_sending_and_records_sent_not_delivered(self):
        cursor = EmailFakeCursor()
        connection = CommitRecordingConnection(cursor)
        with (
            patch.object(
                scheduler_model,
                "get_email_configuration",
                return_value=SimpleNamespace(enabled=True),
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_configured",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_enabled",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(self.items, self.rules, self.templates, self.due),
            ),
            patch.object(
                scheduler_model,
                "send_email_message",
                side_effect=lambda *_args: self.assertGreater(
                    connection.commits,
                    0,
                ) or {
                    "success": True,
                    "error": None,
                    "provider_message_id": None,
                    "channel": "email",
                    "delivered_addresses": ["recipient@example.com"],
                    "failed_addresses": [],
                },
            ) as send,
        ):
            result = scheduler_model.run_email_scheduler(
                None,
                now=self.now,
                run_type="automatic",
            )

        email_log = next(
            row for row in cursor.records_created
            if row["channel"] == "email"
        )
        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(email_log["status"], "sent")
        self.assertEqual(email_log["recipient_snapshot"], "recipient@example.com")
        self.assertIsNone(email_log.get("delivered_at"))
        self.assertEqual(cursor.attempt_records[0]["status"], "sent")
        self.assertEqual(
            cursor.attempt_records[0]["provider_message_id"],
            None,
        )
        send.assert_called_once()

    def test_expiry_between_reservation_and_provider_prevents_email_delivery(self):
        zone = ZoneInfo("America/New_York")
        expiry = datetime(2026, 12, 1, 9, 0, 5)
        now = expiry
        item = dict(self.items[0])
        item["expiry_date"] = expiry
        calls = [0]

        def clock(_now, _timezone_name):
            calls[0] += 1
            value = (
                now.astimezone(timezone.utc)
                if calls[0] <= 3
                else (expiry.replace(tzinfo=zone).astimezone(timezone.utc)
                      + timedelta(seconds=40))
            )
            return value

        with patch.object(scheduler_model, "_scheduler_now_utc", side_effect=clock):
            result, cursor, _connection, send = self.run_email_scheduler(
                items=[item],
                due=[(item, self.rules[0])],
                now=now,
            )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["failedNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "failed")
        self.assertIn("expired before provider delivery",
                      cursor.records_created[0]["error_message"])
        send.assert_not_called()

    def test_scheduler_sends_all_selected_company_email_addresses(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = [
            "recipient@example.com",
            "accounts@example.com",
        ]

        result, _cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            send.call_args.args[0]["email_addresses"],
            ["recipient@example.com", "accounts@example.com"],
        )
        self.assertEqual(send.call_args.args[0]["company_id"], 3)
        send.assert_called_once()

    def test_partial_delivery_retry_targets_only_addresses_not_accepted(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = [
            "recipient@example.com",
            "accounts@example.com",
        ]
        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            send_result={
                "success": False,
                "error": {
                    "code": "provider_unavailable",
                    "detail": "Temporary Brevo failure.",
                },
                "provider_message_id": None,
                "channel": "email",
                "delivered_addresses": ["recipient@example.com"],
                "failed_addresses": ["accounts@example.com"],
            },
        )

        self.assertEqual(result["retryScheduled"], 1)
        self.assertEqual(
            json.loads(cursor.records_created[0]["message_snapshot"])[
                "pending_email_addresses"
            ],
            ["accounts@example.com"],
        )
        message_snapshot = json.loads(
            cursor.records_created[0]["message_snapshot"]
        )
        self.assertEqual(message_snapshot["company_id"], 3)
        self.assertEqual(
            cursor.records_created[0]["recipient_snapshot"],
            "accounts@example.com",
        )
        self.assertEqual(
            send.call_args.args[0]["email_addresses"],
            ["recipient@example.com", "accounts@example.com"],
        )

        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "retrying",
            "retry_count": 1,
        }
        candidate = {
            "reminder_log_id": 42,
            "item_record_id": 11,
            "employee_id": None,
            "matched_recipient_id": 19,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(9, 0),
            "timezone_snapshot": "America/New_York",
            "retry_count": 1,
            "message_snapshot": json.dumps({
                "subject": "Original subject",
                "text_body": "Original body",
                "pending_email_addresses": ["accounts@example.com"],
                "company_id": 3,
            }),
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "current_cycle_id": "cycle-1",
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "company_id": 3,
            "company_name": "Example Company",
            "expiry_date": datetime(2026, 12, 1, 10, 0),
            "rule_name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
            "current_email_addresses": [
                "recipient@example.com",
                "accounts@example.com",
            ],
            "recipient_status": "active",
            "recipient_email_enabled": 1,
        }
        retry_result, _retry_cursor, _retry_connection, retry_send = (
            self.run_email_scheduler(
                due=[],
                existing=existing,
                retry_candidates=[candidate],
            )
        )

        self.assertEqual(retry_result["successfulNotifications"], 1)
        self.assertEqual(
            retry_send.call_args.args[0]["email_addresses"],
            ["accounts@example.com"],
        )

    def test_mixed_permanent_and_temporary_failures_retry_only_temporary(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = [
            "temporary@example.com",
            "permanent@example.com",
        ]
        result, cursor, _connection, _send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            send_result={
                "success": False,
                "error": {"code": "rate_limited"},
                "channel": "email",
                "delivered_addresses": [],
                "failed_addresses": [
                    "temporary@example.com",
                    "permanent@example.com",
                ],
                "retryable_failed_addresses": ["temporary@example.com"],
            },
        )

        self.assertEqual(result["retryScheduled"], 1)
        snapshot = json.loads(
            cursor.records_created[0]["message_snapshot"]
        )
        self.assertEqual(
            snapshot["pending_email_addresses"],
            ["temporary@example.com"],
        )

    def test_empty_failed_list_never_retries_confirmed_success(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = [
            "recipient@example.com",
            "accounts@example.com",
        ]
        result, cursor, _connection, _send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            send_result={
                "success": False,
                "error": {"code": "provider_unavailable"},
                "channel": "email",
                "delivered_addresses": ["recipient@example.com"],
                "failed_addresses": [],
            },
        )

        self.assertEqual(result["retryScheduled"], 1)
        self.assertEqual(
            json.loads(cursor.records_created[0]["message_snapshot"])[
                "pending_email_addresses"
            ],
            ["accounts@example.com"],
        )
        retry_result, _retry_cursor, _connection, retry_send, _existing = (
            self.run_email_retry(
                ["recipient@example.com", "accounts@example.com"],
                ["accounts@example.com"],
            )
        )

        self.assertEqual(retry_result["successfulNotifications"], 1)
        self.assertEqual(
            retry_send.call_args.args[0]["email_addresses"],
            ["accounts@example.com"],
        )

    def test_missing_failed_list_never_retries_confirmed_success(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = [
            "recipient@example.com",
            "accounts@example.com",
        ]
        result, cursor, _connection, _send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            send_result={
                "success": False,
                "error": {"code": "provider_unavailable"},
                "channel": "email",
                "delivered_addresses": ["recipient@example.com"],
            },
        )

        self.assertEqual(result["retryScheduled"], 1)
        self.assertEqual(
            json.loads(cursor.records_created[0]["message_snapshot"])[
                "pending_email_addresses"
            ],
            ["accounts@example.com"],
        )

    def test_legacy_multi_address_retry_is_skipped_for_manual_review(self):
        result, _cursor, _connection, send, existing = self.run_email_retry(
            ["recipient@example.com", "accounts@example.com"],
            None,
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertIn(
            "manual review",
            result["skippedReminders"][0]["reason"],
        )
        self.assertEqual(existing["status"], "retrying")
        send.assert_not_called()

    def test_all_inactive_pending_addresses_are_not_sent(self):
        result, _cursor, _connection, send, existing = self.run_email_retry(
            [],
            ["accounts@example.com"],
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(existing["status"], "failed")
        send.assert_not_called()

    def test_all_active_pending_addresses_are_passed_to_email_service(self):
        result, _cursor, _connection, send, _existing = self.run_email_retry(
            [
                "recipient@example.com",
                "accounts@example.com",
                "hr@example.com",
            ],
            ["accounts@example.com", "hr@example.com"],
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            send.call_args.args[0]["email_addresses"],
            ["accounts@example.com", "hr@example.com"],
        )
        self.assertEqual(send.call_args.args[0]["company_id"], 3)

    def test_item_configuration_change_skips_reserved_email_delivery(self):
        reason = "Notification cancelled because the item's rule was removed."
        with patch.object(
            scheduler_model,
            "_get_item_configuration_delivery_error",
            return_value={
                "code": "item_configuration_changed",
                "detail": reason,
            },
        ):
            result, cursor, _connection, send = self.run_email_scheduler()

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertEqual(cursor.records_created[0]["error_message"], reason)
        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["skippedReminders"][0]["reason"], reason)
        self.assertEqual(cursor.attempt_records[0]["status"], "skipped")
        send.assert_not_called()

    def test_item_configuration_change_skips_email_retry(self):
        reason = "Delivery cancelled because the rule is no longer selected."
        with patch.object(
            scheduler_model,
            "_get_item_configuration_delivery_error",
            return_value={
                "code": "item_configuration_changed",
                "detail": reason,
            },
        ):
            result, cursor, _connection, send, existing = self.run_email_retry(
                ["recipient@example.com"],
                ["recipient@example.com"],
            )

        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(cursor.attempt_records[-1]["status"], "skipped")
        self.assertEqual(existing["error_message"], reason)
        self.assertEqual(result["successfulNotifications"], 0)
        send.assert_not_called()

    def test_retry_is_cancelled_if_reminder_company_changes(self):
        result, _cursor, _connection, send, existing = self.run_email_retry(
            ["recipient@example.com"],
            ["recipient@example.com"],
            snapshot_company_id=2,
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertIn(
            "reminder company changed",
            result["skippedReminders"][0]["reason"],
        )
        self.assertEqual(existing["status"], "retrying")
        send.assert_not_called()

    def test_malformed_delivery_outcomes_do_not_schedule_retry(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = [
            "recipient@example.com",
            "accounts@example.com",
        ]
        result, cursor, _connection, _send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            send_result={
                "success": False,
                "error": {"code": "timeout"},
                "delivered_addresses": "recipient@example.com",
                "failed_addresses": ["accounts@example.com"],
            },
        )

        self.assertEqual(result["retryScheduled"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "failed")
        self.assertEqual(
            cursor.attempt_records[0]["error_message"],
            scheduler_model.EMAIL_DELIVERY_OUTCOME_UNAVAILABLE,
        )

    def test_incomplete_or_contradictory_success_results_fail_closed(self):
        cases = (
            {
                "success": True,
                "error": None,
                "channel": "email",
            },
            {
                "success": True,
                "error": None,
                "channel": "slack",
                "delivered_addresses": ["recipient@example.com"],
                "failed_addresses": [],
            },
            {
                "success": True,
                "error": None,
                "channel": "email",
                "delivered_addresses": ["recipient@example.com"],
                "failed_addresses": ["accounts@example.com"],
            },
            {
                "success": False,
                "error": {"code": "timeout"},
                "delivered_addresses": [],
                "failed_addresses": [
                    "recipient@example.com",
                    "accounts@example.com",
                ],
            },
            {
                "success": False,
                "error": {"code": "timeout"},
                "channel": "email",
                "delivered_addresses": [],
                "failed_addresses": [
                    "recipient@example.com",
                    "accounts@example.com",
                ],
                "retryable_failed_addresses": ["unselected@example.com"],
            },
        )
        for delivery in cases:
            with self.subTest(delivery=delivery):
                item = dict(self.items[0])
                item["email_recipient_addresses"] = [
                    "recipient@example.com",
                    "accounts@example.com",
                ]
                result, cursor, _connection, send = self.run_email_scheduler(
                    items=[item],
                    due=[(item, self.rules[0])],
                    send_result=delivery,
                )

                self.assertEqual(result["successfulNotifications"], 0)
                self.assertEqual(result["retryScheduled"], 0)
                self.assertEqual(cursor.records_created[0]["status"], "failed")
                self.assertEqual(
                    cursor.attempt_records[0]["error_message"],
                    scheduler_model.EMAIL_DELIVERY_OUTCOME_UNAVAILABLE,
                )
                send.assert_called_once()

    def test_malformed_success_flag_is_not_recorded_as_sent(self):
        item = dict(self.items[0])
        item["email_recipient_addresses"] = ["recipient@example.com"]
        result, cursor, _connection, _send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            send_result={
                "success": "false",
                "error": {"code": "timeout"},
                "delivered_addresses": ["recipient@example.com"],
                "failed_addresses": [],
            },
        )

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertEqual(result["retryScheduled"], 0)
        self.assertEqual(cursor.records_created[0]["status"], "failed")
        self.assertEqual(
            cursor.attempt_records[0]["error_message"],
            scheduler_model.EMAIL_DELIVERY_OUTCOME_UNAVAILABLE,
        )

    def test_email_disabled_for_recipient_is_skipped(self):
        self.items[0]["email_recipient_enabled"] = False

        result, cursor, _connection, send = self.run_email_scheduler()

        self.assertEqual(result["successfulNotifications"], 0)
        self.assertIn("Email is disabled", result["skippedReminders"][0]["reason"])
        self.assertFalse(cursor.attempt_records)
        send.assert_not_called()

    def test_inactive_recipient_is_skipped(self):
        self.items[0]["email_recipient_status"] = "inactive"

        result, cursor, _connection, send = self.run_email_scheduler()

        self.assertIn("No active recipient", result["skippedReminders"][0]["reason"])
        self.assertFalse(cursor.attempt_records)
        send.assert_not_called()

    def test_invalid_recipient_email_is_skipped(self):
        self.items[0]["email_recipient_email"] = "not-an-email"
        self.items[0]["email_recipient_addresses"] = ["not-an-email"]

        result, cursor, _connection, send = self.run_email_scheduler()

        self.assertIn(
            "no valid associated company email address",
            result["skippedReminders"][0]["reason"],
        )
        self.assertFalse(cursor.attempt_records)
        send.assert_not_called()

    def test_master_switch_disabled_does_not_open_database(self):
        with (
            patch.object(
                scheduler_model,
                "is_email_delivery_enabled",
                return_value=False,
            ),
            patch.object(scheduler_model, "_get_connection") as get_connection,
            patch.object(scheduler_model, "send_email_message") as send,
        ):
            result = scheduler_model.run_email_scheduler(None)

        self.assertIsNone(result)
        get_connection.assert_not_called()
        send.assert_not_called()

    def test_incomplete_brevo_configuration_skips_without_sending(self):
        cursor = EmailFakeCursor()
        connection = CommitRecordingConnection(cursor)
        with (
            patch.object(
                scheduler_model,
                "is_email_delivery_enabled",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_configured",
                return_value=False,
            ),
            patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(self.items, self.rules, self.templates, self.due),
            ),
            patch.object(scheduler_model, "send_email_message") as send,
        ):
            result = scheduler_model.run_email_scheduler(
                None,
                now=self.now,
                run_type="manual",
            )

        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        self.assertIn(
            "Brevo email configuration",
            result["skippedReminders"][0]["reason"],
        )
        self.assertFalse(cursor.attempt_records)
        send.assert_not_called()

    def test_application_channel_and_template_gates_are_required(self):
        result, cursor, _connection, send = self.run_email_scheduler(
            app_email_enabled=0,
        )

        self.assertIn(
            "application settings",
            result["skippedReminders"][0]["reason"],
        )
        self.assertFalse(cursor.attempt_records)
        send.assert_not_called()

        self.templates["email"]["enabled"] = False
        result, cursor, _connection, send = self.run_email_scheduler()

        self.assertIn("template is disabled", result["skippedReminders"][0]["reason"])
        self.assertFalse(cursor.attempt_records)
        send.assert_not_called()

    def test_application_email_setting_string_one_is_loaded_as_enabled(self):
        result, cursor, _connection, send = self.run_email_scheduler(
            app_email_enabled="1",
        )

        self.assertEqual(result["successfulNotifications"], 1)
        settings_queries = [
            query for query in cursor.queries
            if (
                "select timezone, reminders_enabled, email_enabled "
                "from application_settings"
            ) in query
        ]
        self.assertEqual(len(settings_queries), 1)
        run_details = json.loads(cursor.activity_records[-1][-1])
        self.assertTrue(run_details["application_email_enabled"])
        self.assertEqual(run_details["catch_up_window_minutes"], 1440)
        send.assert_called_once()

    def test_application_email_setting_string_zero_is_disabled(self):
        result, cursor, _connection, send = self.run_email_scheduler(
            app_email_enabled="0",
        )

        self.assertIn(
            "application settings",
            result["skippedReminders"][0]["reason"],
        )
        run_details = json.loads(cursor.activity_records[-1][-1])
        self.assertFalse(run_details["application_email_enabled"])
        send.assert_not_called()

    def test_application_email_setting_is_read_again_on_next_run(self):
        disabled, _cursor, _connection, disabled_send = (
            self.run_email_scheduler(app_email_enabled=0)
        )
        enabled, _cursor, _connection, enabled_send = (
            self.run_email_scheduler(app_email_enabled=1)
        )

        self.assertIn(
            "application settings",
            disabled["skippedReminders"][0]["reason"],
        )
        self.assertEqual(enabled["successfulNotifications"], 1)
        disabled_send.assert_not_called()
        enabled_send.assert_called_once()

    def test_email_overdue_window_keeps_slack_grace_policy_separate(self):
        item = dict(self.items[0])
        item["expiry_date"] = self.now.replace(tzinfo=None) + timedelta(days=2)
        rule = {
            "id": 3,
            "rule_code": "1_DAY",
            "name": "1 Day Before",
            "interval_unit": "days",
            "interval_value": 1,
        }
        item["_scheduled_at"] = self.now.replace(tzinfo=None)
        due = [(item, rule)]
        zone = "America/New_York"
        window = timedelta(minutes=1440)

        for delay in (
            timedelta(seconds=34),
            timedelta(seconds=35),
            timedelta(minutes=5),
            timedelta(hours=6),
        ):
            with self.subTest(delay=delay):
                current_due, missed_due = (
                    scheduler_model._partition_automatic_email_due_reminders(
                        due,
                        self.now + delay,
                        {},
                        zone,
                        window,
                    )
                )
                self.assertEqual(current_due, due)
                self.assertEqual(missed_due, [])

        current_due, missed_due = (
            scheduler_model._partition_automatic_email_due_reminders(
                due,
                self.now + window + timedelta(seconds=1),
                {},
                zone,
                window,
            )
        )
        self.assertEqual(current_due, [])
        self.assertEqual(missed_due, due)

    def test_email_catch_up_sends_reminder_overdue_by_hours(self):
        item = dict(self.items[0])
        item["expiry_date"] = self.now.replace(tzinfo=None) + timedelta(days=1)
        item["_scheduled_at"] = self.now.replace(tzinfo=None)
        rule = {
            "id": 3,
            "rule_code": "1_DAY",
            "name": "1 Day Before",
            "interval_unit": "days",
            "interval_value": 1,
        }
        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            now=self.now + timedelta(hours=6),
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "sent")
        send.assert_called_once()

    def test_expired_item_does_not_receive_an_overdue_reminder(self):
        result, cursor, _connection, send = self.run_email_scheduler(
            now=self.now + timedelta(days=1, seconds=1),
        )

        self.assertIsNone(result)
        self.assertEqual(cursor.records_created, [])
        send.assert_not_called()

    def test_friday_to_monday_recovery_includes_weekend_and_monday(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        due = []
        friday = date(2026, 3, 6)
        for offset in range(4):
            scheduled = datetime.combine(
                friday + timedelta(days=offset),
                time(9, 0),
            )
            item = {
                "item_record_id": 11,
                "renewal_cycle_id": "cycle-1",
                "_scheduled_at": scheduled,
            }
            due.append((item, rule))

        monday = datetime(
            2026, 3, 9, 9, 31, tzinfo=ZoneInfo("America/New_York")
        )
        friday_key = scheduler_model._reminder_status_key(*due[0])
        existing = {
            friday_key: {"status": "sent", "attempt_count": 1},
        }
        recovery_window = timedelta(days=5)
        current, missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                due,
                monday,
                existing,
                "America/New_York",
                recovery_window,
            )
        )

        self.assertEqual(
            [scheduler_model._scheduled_datetime_for(item, rule).date()
             for item, rule in current],
            [date(2026, 3, 7), date(2026, 3, 8), date(2026, 3, 9)],
        )
        self.assertEqual(missed, [])
        recovered = scheduler_model._recovery_reminder_keys(
            current,
            monday,
            "America/New_York",
            timedelta(minutes=1440),
        )
        self.assertEqual(
            recovered,
            {
                scheduler_model._reminder_status_key(*current[0]),
                scheduler_model._reminder_status_key(*current[1]),
            },
        )

        for item, rule in current[:2]:
            existing[scheduler_model._reminder_status_key(item, rule)] = {
                "status": "sent",
                "attempt_count": 1,
            }
        after_restart, _missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                due,
                monday,
                existing,
                "America/New_York",
                recovery_window,
            )
        )
        self.assertEqual(after_restart, [current[2]])

    def test_automatic_recovery_respects_the_configured_window(self):
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "_scheduled_at": datetime(2026, 12, 1, 9, 0),
        }
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        current, missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                [(item, rule)],
                datetime(
                    2026, 12, 9, 9, 0,
                    tzinfo=ZoneInfo("America/New_York"),
                ),
                {},
                "America/New_York",
                timedelta(days=2),
            )
        )

        self.assertEqual(current, [])
        self.assertEqual(missed, [(item, rule)])

    def test_multi_day_recovery_for_each_weekday_through_thirty_days(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        monday = date(2027, 1, 4)
        for weekday_offset in range(7):
            resumed_date = monday + timedelta(days=weekday_offset)
            for downtime_days in (2, 5, 7, 10, 30):
                with self.subTest(
                    weekday=resumed_date.strftime("%A"),
                    downtime_days=downtime_days,
                ):
                    resumed_at = datetime.combine(
                        resumed_date,
                        time(9, 1),
                        tzinfo=ZoneInfo("America/New_York"),
                    )
                    item = {
                        "item_record_id": weekday_offset + 1,
                        "renewal_cycle_id": "cycle-1",
                        "_scheduled_at": datetime.combine(
                            resumed_date - timedelta(days=downtime_days),
                            time(9, 0),
                        ),
                    }
                    configured_window = timedelta(
                        days=downtime_days,
                        minutes=2,
                    )
                    email_due, email_missed = (
                        scheduler_model._partition_automatic_email_due_reminders(
                            [(item, rule)],
                            resumed_at,
                            {},
                            "America/New_York",
                            configured_window,
                        )
                    )
                    slack_due, slack_missed = (
                        scheduler_model._partition_automatic_due_reminders(
                            [(item, rule)],
                            resumed_at,
                            {},
                            "America/New_York",
                            configured_window,
                        )
                    )
                    self.assertEqual(email_due, [(item, rule)])
                    self.assertEqual(slack_due, [(item, rule)])
                    self.assertEqual(email_missed, [])
                    self.assertEqual(slack_missed, [])

    def test_recovery_keeps_original_schedule_and_is_batched(self):
        item = dict(
            self.items[0],
            expiry_date=datetime(2027, 1, 1, 9, 0),
            _scheduled_at=datetime(2026, 12, 1, 9, 0),
        )
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        due_at = datetime(
            2026, 12, 31, 9, 1, tzinfo=ZoneInfo("America/New_York")
        )

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("EMAIL_CATCH_UP_WINDOW_MINUTES", None)
            result, cursor, _connection, send = self.run_email_scheduler(
                items=[item],
                due=[(item, rule)],
                now=due_at,
            )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(result["recoveryCandidates"], 1)
        self.assertEqual(result["recoveredNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["scheduled_date"], date(2026, 12, 1))
        self.assertEqual(cursor.records_created[0]["scheduled_time"], time(9, 0))
        self.assertEqual(
            cursor.records_created[0]["timezone_snapshot"],
            "America/New_York",
        )
        send.assert_called_once()

    def test_automatic_delivery_reservations_are_batched(self):
        items = []
        due = []
        rule = self.rules[0]
        for item_id in range(101):
            item = dict(
                self.items[0],
                item_record_id=1000 + item_id,
                item_id=f"CERT-{item_id}",
            )
            items.append(item)
            due.append((item, rule))

        result, cursor, _connection, send = self.run_email_scheduler(
            items=items,
            due=due,
        )

        self.assertEqual(send.call_count, scheduler_model.MAX_AUTOMATIC_REMINDER_BATCH_SIZE)
        self.assertEqual(len(cursor.records_created), scheduler_model.MAX_AUTOMATIC_REMINDER_BATCH_SIZE)
        self.assertEqual(result["remindersFound"], 101)

        persisted_statuses = {
            scheduler_model._reminder_status_key(item, rule): {
                "status": "sent",
                "attempt_count": 1,
            }
            for item, rule in due[:scheduler_model.MAX_AUTOMATIC_REMINDER_BATCH_SIZE]
        }
        with patch.object(
            scheduler_model,
            "_get_existing_email_reminder_statuses",
            return_value=persisted_statuses,
        ):
            next_result, next_cursor, _next_connection, next_send = (
                self.run_email_scheduler(items=items, due=due)
            )

        self.assertEqual(next_send.call_count, 1)
        self.assertEqual(len(next_cursor.records_created), 1)
        self.assertEqual(next_cursor.records_created[0]["item_record_id"], 1100)

    def test_future_email_reminder_is_not_sent_early(self):
        result, _cursor, _connection, send = self.run_email_scheduler(
            now=self.now - timedelta(seconds=1),
        )

        self.assertIsNone(result)
        send.assert_not_called()

    def test_catch_up_does_not_bypass_existing_delivery_cycle(self):
        for status, attempt_status in (
            ("sent", "sent"),
            ("pending", "pending"),
            ("retrying", "failed"),
        ):
            with self.subTest(status=status):
                existing = {
                    "id": 42,
                    "item_record_id": 11,
                    "reminder_rule_id": 3,
                    "renewal_cycle_id": "cycle-1",
                    "channel": "email",
                    "status": status,
                    "retry_count": 1,
                    "attempt_records": [{
                        "id": 920,
                        "reminder_log_id": 42,
                        "attempt_number": 1,
                        "status": attempt_status,
                    }],
                }

                result, cursor, _connection, send = self.run_email_scheduler(
                    existing=existing,
                    now=self.now + timedelta(hours=6),
                )

                self.assertIsNone(result)
                self.assertEqual(cursor.records_created, [])
                send.assert_not_called()

    def test_catch_up_isolated_by_renewal_cycle(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "previous-cycle",
            "channel": "email",
            "status": "sent",
            "retry_count": 1,
            "attempt_records": [{
                "id": 920,
                "reminder_log_id": 42,
                "attempt_number": 1,
                "status": "sent",
            }],
        }
        self.items[0]["renewal_cycle_id"] = "current-cycle"
        item = dict(self.items[0])
        item["expiry_date"] = self.now.replace(tzinfo=None) + timedelta(days=1)
        item["_scheduled_at"] = self.now.replace(tzinfo=None)
        rule = {
            "id": 3,
            "rule_code": "1_DAY",
            "name": "1 Day Before",
            "interval_unit": "days",
            "interval_value": 1,
        }

        result, cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, rule)],
            existing=existing,
            now=self.now + timedelta(hours=6),
        )

        self.assertEqual(cursor.records_created, [])
        send.assert_not_called()

    def test_concurrent_email_reservation_does_not_send_twice(self):
        cursor = ConcurrentEmailReservationCursor(
            existing={
                "id": 42,
                "item_record_id": 11,
                "reminder_rule_id": 3,
                "renewal_cycle_id": "cycle-1",
                "channel": "email",
                "status": "scheduled",
            },
        )

        reservation, reason = scheduler_model._reserve_email_reminder(
            cursor,
            run_id=77,
            item=self.items[0],
            rule=self.rules[0],
            scheduled_at=self.now,
            timezone_name="America/New_York",
            cycle_id="cycle-1",
            email_address="recipient@example.com",
            message_snapshot="{}",
            reserved_at=self.now,
        )

        self.assertIsNone(reservation)
        self.assertIn("reserved by another run", reason)
        self.assertEqual(cursor.attempt_records, [])

    def test_retry_is_not_due_before_five_minutes_and_is_due_at_five(self):
        candidate = {
            "timezone_snapshot": "America/New_York",
            "next_retry_at": datetime(2026, 12, 1, 9, 5),
        }

        self.assertFalse(scheduler_model._is_retry_due(
            candidate,
            datetime(2026, 12, 1, 14, 4, 59, tzinfo=timezone.utc),
        ))
        self.assertTrue(scheduler_model._is_retry_due(
            candidate,
            datetime(2026, 12, 1, 14, 5, tzinfo=timezone.utc),
        ))

    def test_email_catch_up_setting_defaults_and_rejects_invalid_values(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("EMAIL_CATCH_UP_WINDOW_MINUTES", None)
            self.assertEqual(
                scheduler_model._email_catch_up_window_minutes(),
                32 * 24 * 60,
            )

            with patch.dict(
                os.environ,
                {"EMAIL_CATCH_UP_WINDOW_MINUTES": "90"},
            ):
                self.assertEqual(
                    scheduler_model._email_catch_up_window_minutes(),
                    90,
                )

        with patch.dict(
            os.environ,
            {"EMAIL_CATCH_UP_WINDOW_MINUTES": "not-a-number"},
        ):
            with self.assertRaisesRegex(ValueError, "EMAIL_CATCH_UP_WINDOW_MINUTES"):
                scheduler_model._email_catch_up_window_minutes()

    def test_upcoming_preview_matches_email_channel_eligibility(self):
        filters = {"page": 1, "page_size": 100}
        eligible_cursor = UpcomingEmailPreviewCursor(app_email_enabled="1")
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=UpcomingEmailPreviewConnection(eligible_cursor),
        ):
            eligible = scheduler_model.get_upcoming_reminders(filters)

        self.assertIn("email", eligible["records"][0]["channels"])

        disabled_cursor = UpcomingEmailPreviewCursor(app_email_enabled="0")
        with patch.object(
            scheduler_model,
            "_get_connection",
            return_value=UpcomingEmailPreviewConnection(disabled_cursor),
        ):
            disabled = scheduler_model.get_upcoming_reminders(filters)

        self.assertNotIn("email", disabled["records"][0]["channels"])

    def test_employee_email_is_not_used_when_recipient_email_is_missing(self):
        self.items[0]["email_recipient_email"] = None
        self.items[0]["email_recipient_addresses"] = []

        result, cursor, _connection, send = self.run_email_scheduler()

        self.assertIn(
            "no active associated company email address",
            result["skippedReminders"][0]["reason"],
        )
        self.assertEqual(cursor.records_created[0]["recipient_snapshot"], None)
        send.assert_not_called()

    def test_email_recipient_selection_uses_company_and_item_pair(self):
        cursor = RecipientSelectionCursor([
            {
                "company_id": 3,
                "item_record_id": 11,
                "email_recipient_id": 19,
                "email_recipient_status": "active",
                "email_recipient_enabled": 1,
                "email_recipient_employee_id": None,
            },
            {
                "company_id": 3,
                "item_record_id": 12,
                "email_recipient_id": 20,
                "email_recipient_status": "active",
                "email_recipient_enabled": 1,
                "email_recipient_employee_id": None,
            },
        ], [
            {"recipient_id": 19, "email_address": "recipient@example.com"},
            {"recipient_id": 19, "email_address": "second@example.com"},
            {"recipient_id": 19, "email_address": "RECIPIENT@example.com"},
            {"recipient_id": 20, "email_address": "wrong-item@example.com"},
        ])
        item = {
            "company_id": 3,
            "item_record_id": 11,
            "employee_email": "employee@example.com",
        }

        scheduler_model._attach_email_recipients(cursor, [item])

        self.assertIn(
            "where (recipients.company_id = %s and selected.item_record_id = %s)",
            cursor.query_history[0][0],
        )
        self.assertNotIn("email,", cursor.query_history[0][0])
        self.assertEqual(cursor.query_history[0][1], (3, 11))
        self.assertEqual(item["email_recipient_email"], "recipient@example.com")
        self.assertEqual(
            item["email_recipient_addresses"],
            ["recipient@example.com", "second@example.com"],
        )
        self.assertEqual(item["email_recipient_id"], 19)
        self.assertIn("cea.is_active = 1", cursor.query_history[1][0])
        self.assertIn("cea.company_id = r.company_id", cursor.query_history[1][0])

        updated_cursor = RecipientSelectionCursor([{
            "company_id": 3,
            "item_record_id": 11,
            "email_recipient_id": 19,
            "email_recipient_status": "active",
            "email_recipient_enabled": 1,
            "email_recipient_employee_id": None,
        }], [{
            "recipient_id": 19,
            "email_address": "updated@example.com",
        }])
        scheduler_model._attach_email_recipients(updated_cursor, [item])

        self.assertEqual(item["email_recipient_email"], "updated@example.com")

    def test_existing_email_cycle_prevents_a_second_reservation(self):
        cursor = EmailFakeCursor(existing={
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "sent",
            "attempt_count": 1,
        })

        reservation, reason = scheduler_model._reserve_email_reminder(
            cursor,
            run_id=77,
            item=self.items[0],
            rule=self.rules[0],
            scheduled_at=datetime(2026, 12, 1, 9, 0),
            timezone_name="America/New_York",
            cycle_id="cycle-1",
            email_address="recipient@example.com",
            message_snapshot="{}",
            reserved_at=datetime(2026, 12, 1, 9, 0),
        )

        self.assertIsNone(reservation)
        self.assertIn("already exists", reason)
        self.assertEqual(cursor.records_created, [])
        self.assertEqual(cursor.attempt_records, [])

    def test_safe_processing_only_reserves_records_without_sending(self):
        cursor = EmailFakeCursor(app_email_enabled=1)
        connection = CommitRecordingConnection(cursor)
        with (
            patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(self.items, self.rules, self.templates, self.due),
            ),
            patch.object(scheduler_model, "send_email_message") as send_email,
            patch.object(scheduler_model, "send_slack_message") as send_slack,
        ):
            result = scheduler_model.run_safe_scheduler(
                7,
                now=self.now,
            )

        email_log = next(
            row for row in cursor.records_created
            if row["channel"] == "email"
        )
        self.assertEqual(email_log["status"], "scheduled")
        self.assertFalse(cursor.attempt_records)
        self.assertFalse(result["deliveryEnabled"])
        send_email.assert_not_called()
        send_slack.assert_not_called()

    def test_manual_delivery_respects_stop_all_messages(self):
        cursor = EmailFakeCursor(stop_all=True)
        connection = CommitRecordingConnection(cursor)
        with (
            patch.object(
                scheduler_model,
                "get_email_configuration",
                return_value=SimpleNamespace(
                    enabled=True,
                ),
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_configured",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "is_email_delivery_enabled",
                return_value=True,
            ),
            patch.object(
                scheduler_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(
                scheduler_model,
                "_get_due_reminders",
                return_value=(self.items, self.rules, self.templates, self.due),
            ),
            patch.object(scheduler_model, "send_email_message") as send,
        ):
            result = scheduler_model.run_email_scheduler(
                7,
                now=self.now,
                run_type="manual",
            )

        self.assertTrue(result["notificationsPaused"])
        self.assertEqual(cursor.records_created[0]["status"], "skipped")
        send.assert_not_called()

    def test_retry_uses_current_recipient_email(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "retrying",
            "retry_count": 1,
            "recipient_snapshot": "recipient@example.com",
            "attempt_records": [{
                "id": 920,
                "reminder_log_id": 42,
                "attempt_number": 1,
                "attempted_at": datetime(2026, 12, 1, 8, 50),
                "status": "failed",
            }],
        }
        candidate = {
            "reminder_log_id": 42,
            "item_record_id": 11,
            "employee_id": None,
            "matched_recipient_id": 19,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(9, 0),
            "timezone_snapshot": "America/New_York",
            "retry_count": 1,
            "recipient_snapshot": "recipient@example.com",
            "message_snapshot": json.dumps({
                "subject": "Original subject",
                "text_body": "Original body",
                "pending_email_addresses": ["recipient@example.com"],
                "company_id": 3,
            }),
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "current_cycle_id": "cycle-1",
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "company_id": 3,
            "company_name": "NextGen Solutions Corporation",
            "expiry_date": datetime(2026, 12, 1, 10, 0),
            "rule_name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
            "current_email_addresses": ["recipient@example.com"],
            "recipient_status": "active",
            "recipient_email_enabled": 1,
        }

        result, cursor, _connection, send = self.run_email_scheduler(
            due=[],
            existing=existing,
            retry_candidates=[candidate],
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            send.call_args.args[0]["email_addresses"],
            ["recipient@example.com"],
        )
        self.assertEqual(cursor.attempt_records[-1]["attempt_number"], 2)

    def test_retry_uses_updated_recipient_email_without_using_old_address(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "retrying",
            "retry_count": 1,
            "recipient_snapshot": "original@example.com",
        }
        candidate = {
            "reminder_log_id": 42,
            "item_record_id": 11,
            "employee_id": None,
            "matched_recipient_id": 19,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(9, 0),
            "timezone_snapshot": "America/New_York",
            "retry_count": 1,
            "recipient_snapshot": "original@example.com",
            "message_snapshot": json.dumps({
                "subject": "Original subject",
                "text_body": "Original body",
                "pending_email_addresses": ["new-address@example.com"],
                "company_id": 3,
            }),
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "current_cycle_id": "cycle-1",
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "company_id": 3,
            "company_name": "NextGen Solutions Corporation",
            "expiry_date": datetime(2026, 12, 1, 10, 0),
            "rule_name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
            "current_email_addresses": ["new-address@example.com"],
            "recipient_status": "active",
            "recipient_email_enabled": 1,
        }

        result, cursor, _connection, send = self.run_email_scheduler(
            due=[],
            existing=existing,
            retry_candidates=[candidate],
        )

        self.assertEqual(result["successfulNotifications"], 1)
        self.assertEqual(
            send.call_args.args[0]["email_addresses"],
            ["new-address@example.com"],
        )
        self.assertEqual(existing["recipient_snapshot"], "new-address@example.com")
        send.assert_called_once()

    def test_existing_scheduled_reminder_uses_updated_recipient_email(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "scheduled",
            "retry_count": 0,
            "recipient_snapshot": "abc@gmail.com",
            "attempt_records": [],
        }
        item = dict(self.items[0])
        item["email_recipient_email"] = "def@gmail.com"
        item["email_recipient_addresses"] = ["def@gmail.com"]

        _result, _cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            existing=existing,
            run_type="manual",
        )

        self.assertEqual(
            send.call_args.args[0]["email_addresses"],
            ["def@gmail.com"],
        )
        self.assertEqual(existing["recipient_snapshot"], "def@gmail.com")
        send.assert_called_once()

    def test_pending_reminder_is_not_resent_to_stale_recipient_email(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "pending",
            "retry_count": 0,
            "recipient_snapshot": "abc@gmail.com",
            "attempt_records": [{
                "id": 920,
                "reminder_log_id": 42,
                "attempt_number": 1,
                "status": "pending",
            }],
        }
        item = dict(self.items[0])
        item["email_recipient_email"] = "def@gmail.com"
        item["email_recipient_addresses"] = ["def@gmail.com"]

        _result, _cursor, _connection, send = self.run_email_scheduler(
            items=[item],
            due=[(item, self.rules[0])],
            existing=existing,
            run_type="manual",
        )

        send.assert_not_called()
        self.assertEqual(existing["recipient_snapshot"], "abc@gmail.com")

    def test_terminal_skipped_email_occurrence_cannot_be_reserved_again(self):
        reason = (
            "Skipped because its scheduled time was more than 1440 minutes "
            "overdue, beyond the configured email catch-up window."
        )
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "skipped",
            "scheduled_date": date(2026, 11, 25),
            "error_message": reason,
        }
        cursor = EmailFakeCursor(existing=existing)
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": datetime(2026, 12, 25, 9, 0),
        }
        rule = {
            "id": 3,
            "rule_code": "1_MONTH",
            "interval_unit": "months",
            "interval_value": 1,
        }

        reservation, skip_reason = scheduler_model._reserve_email_reminder(
            cursor,
            run_id=77,
            item=item,
            rule=rule,
            scheduled_at=datetime(2026, 11, 25, 9, 0),
            timezone_name="America/New_York",
            cycle_id="cycle-1",
            email_address="recipient@example.com",
            message_snapshot="{}",
            reserved_at=datetime(2026, 12, 1, 9, 0),
        )

        self.assertIsNone(reservation)
        self.assertIsNotNone(skip_reason)
        self.assertEqual(existing["status"], "skipped")
        self.assertEqual(cursor.attempt_records, [])

    def test_overdue_email_retry_is_skipped_when_item_expires_today(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "retrying",
            "retry_count": 1,
            "recipient_snapshot": "recipient@example.com",
        }
        candidate = {
            "reminder_log_id": 42,
            "item_record_id": 11,
            "employee_id": None,
            "matched_recipient_id": 19,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "scheduled_date": date(2026, 11, 30),
            "scheduled_time": time(9, 0),
            "timezone_snapshot": "America/New_York",
            "retry_count": 1,
            "recipient_snapshot": "recipient@example.com",
            "message_snapshot": json.dumps({
                "subject": "Original subject",
                "text_body": "Original body",
                "pending_email_addresses": ["recipient@example.com"],
                "company_id": 3,
            }),
            "attempted_at": datetime(2026, 11, 30, 9, 0),
            "current_cycle_id": "cycle-1",
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "company_id": 3,
            "company_name": "NextGen Solutions Corporation",
            "expiry_date": datetime(2026, 12, 1, 8, 0),
            "rule_name": "1 Day Before",
            "interval_unit": "days",
            "interval_value": 1,
            "current_email_addresses": ["recipient@example.com"],
            "recipient_status": "active",
            "recipient_email_enabled": 1,
        }

        result, _cursor, _connection, send = self.run_email_scheduler(
            due=[],
            existing=existing,
            retry_candidates=[candidate],
        )

        self.assertIn("item has expired", result["skippedReminders"][0]["reason"])
        self.assertEqual(existing["status"], "failed")
        send.assert_not_called()

    def test_temporary_delivery_failure_is_scheduled_for_retry(self):
        result, cursor, _connection, send = self.run_email_scheduler(
            send_result={
                "success": False,
                "error": {
                    "code": "timeout",
                    "detail": "Connection timed out.",
                },
                "provider_message_id": None,
                "channel": "email",
                "delivered_addresses": [],
                "failed_addresses": ["recipient@example.com"],
            },
        )

        self.assertEqual(result["retryScheduled"], 1)
        self.assertEqual(result["failedNotifications"], 1)
        self.assertEqual(cursor.records_created[0]["status"], "retrying")
        self.assertEqual(cursor.attempt_records[0]["status"], "failed")
        send.assert_called_once()

    def test_brevo_rate_limit_and_server_errors_are_scheduled_for_retry(self):
        for error_code in ("rate_limited", "provider_unavailable"):
            with self.subTest(error_code=error_code):
                result, cursor, _connection, send = self.run_email_scheduler(
                    send_result={
                        "success": False,
                        "error": {
                            "code": error_code,
                            "detail": "Provider error detail is ignored.",
                        },
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": ["recipient@example.com"],
                    },
                )

                self.assertEqual(result["retryScheduled"], 1)
                self.assertEqual(cursor.records_created[0]["status"], "retrying")
                self.assertEqual(cursor.attempt_records[0]["status"], "failed")
                self.assertEqual(
                    cursor.attempt_records[0]["error_message"],
                    (
                        "The Brevo API rate limit was exceeded."
                        if error_code == "rate_limited"
                        else "The Brevo API is temporarily unavailable."
                    ),
                )
                send.assert_called_once()

    def test_changed_renewal_cycle_cancels_retry_without_delivery(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "old-cycle",
            "channel": "email",
            "status": "retrying",
            "retry_count": 1,
            "recipient_snapshot": "recipient@example.com",
        }
        candidate = {
            "reminder_log_id": 42,
            "item_record_id": 11,
            "employee_id": None,
            "matched_recipient_id": 19,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "old-cycle",
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(9, 0),
            "timezone_snapshot": "America/New_York",
            "retry_count": 1,
            "recipient_snapshot": "recipient@example.com",
            "message_snapshot": json.dumps({
                "subject": "Original subject",
                "text_body": "Original body",
                "pending_email_addresses": ["recipient@example.com"],
                "company_id": 3,
            }),
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "current_cycle_id": "new-cycle",
            "item_id": "CERT-11",
            "item_name": "Certificate",
            "company_id": 3,
            "company_name": "NextGen Solutions Corporation",
            "expiry_date": datetime(2026, 12, 1, 10, 0),
            "rule_name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
            "current_email_addresses": ["recipient@example.com"],
            "recipient_status": "active",
            "recipient_email_enabled": 1,
        }

        result, _cursor, _connection, send = self.run_email_scheduler(
            due=[],
            existing=existing,
            retry_candidates=[candidate],
        )

        self.assertIn("renewal cycle changed", result["skippedReminders"][0]["reason"])
        send.assert_not_called()

    def test_stale_pending_email_is_marked_failed_without_redelivery(self):
        pending = {
            "reminder_log_id": 42,
            "scheduler_run_id": 77,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "timezone_snapshot": "America/New_York",
            "run_timezone_snapshot": "America/New_York",
            "run_status": "running",
            "attempt_id": 920,
            "attempt_number": 1,
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(9, 0),
            "retry_count": 0,
        }
        cursor = EmailFakeCursor(stale_pending=[pending])
        cursor.attempt_records = [{
            "id": 920,
            "reminder_log_id": 42,
            "attempt_number": 1,
            "status": "pending",
        }]

        recovered = scheduler_model._recover_stale_pending_email_reminders(
            cursor,
            datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
        )

        self.assertEqual(recovered, {"count": 1, "failed": 1})
        self.assertEqual(cursor.attempt_records[0]["status"], "failed")
        self.assertEqual(cursor.run_records[0]["status"], "failed")
        self.assertNotIn(
            "reminder_rule_activation",
            " ".join(cursor.queries),
        )

    def test_prestartup_pending_email_is_skipped_during_recovery(self):
        pending = {
            "reminder_log_id": 42,
            "scheduler_run_id": 77,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "timezone_snapshot": "America/New_York",
            "run_timezone_snapshot": "America/New_York",
            "run_status": "running",
            "attempt_id": 920,
            "attempt_number": 1,
            "attempted_at": datetime(2026, 12, 1, 8, 50),
            "scheduled_date": date(2026, 12, 1),
            "scheduled_time": time(8, 0),
            "retry_count": 0,
        }
        cursor = EmailFakeCursor(stale_pending=[pending])
        cursor.attempt_records = [{
            "id": 920,
            "reminder_log_id": 42,
            "attempt_number": 1,
            "status": "pending",
        }]

        recovered = scheduler_model._recover_stale_pending_email_reminders(
            cursor,
            datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc),
            startup_at=datetime(
                2026, 12, 1, 9, 0, tzinfo=ZoneInfo("America/New_York")
            ),
        )

        self.assertEqual(recovered, {"count": 1, "failed": 0})
        self.assertEqual(cursor.existing["status"], "skipped")
        self.assertEqual(
            cursor.existing["error_message"],
            scheduler_model.PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        self.assertEqual(cursor.attempt_records[0]["status"], "failed")
        self.assertEqual(cursor.run_records[0]["status"], "completed")

    def test_four_attempt_limit_disables_retry_after_final_failure(self):
        cursor = EmailFakeCursor(existing={
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "pending",
            "retry_count": 3,
        })
        cursor.attempt_records = [{
            "id": 923,
            "reminder_log_id": 42,
            "attempt_number": 4,
            "status": "pending",
        }]
        reservation = {
            "reminder_log_id": 42,
            "attempt_number": 4,
            "item": self.items[0],
            "rule": self.rules[0],
            "email_address": "recipient@example.com",
            "email_addresses": ["recipient@example.com"],
            "message": {
                "subject": "Original subject",
                "text_body": "Original body",
                "html_body": None,
            },
            "message_snapshot": "{}",
        }

        status, _error, retryable = scheduler_model._record_email_attempt(
            cursor,
            admin_id=None,
            run_id=77,
            reservation=reservation,
            delivery={
                "success": False,
                "error": {
                    "code": "timeout",
                    "detail": "Connection timed out.",
                },
                "delivered_addresses": [],
                "failed_addresses": ["recipient@example.com"],
            },
            attempted_at=datetime(2026, 12, 1, 9, 0),
            completed_at=datetime(2026, 12, 1, 9, 0),
        )

        self.assertEqual(status, "failed")
        self.assertFalse(retryable)


    def test_calendar_month_and_daily_range_calculations(self):
        month_end = datetime(2028, 3, 31, 9, 0)
        self.assertEqual(
            scheduler_model._add_months(month_end, -3),
            datetime(2027, 12, 31, 9, 0),
        )
        leap_year = datetime(2028, 2, 29, 9, 0)
        self.assertEqual(
            scheduler_model._add_months(leap_year, -1),
            datetime(2028, 1, 29, 9, 0),
        )

        item = {
            "expiry_date": datetime(2027, 12, 17, 9, 0),
        }
        rule = {
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        dates = [
            value.date()
            for value in scheduler_model._daily_reminder_datetimes(item, rule)
        ]
        self.assertEqual(dates[0], date(2027, 11, 18))
        self.assertEqual(dates[-1], date(2027, 12, 16))
        self.assertNotIn(date(2027, 11, 17), dates)
        self.assertNotIn(date(2027, 12, 17), dates)
        self.assertEqual(len(dates), len(set(dates)))

    def test_dynamic_daily_reminder_wording(self):
        item = {"expiry_date": datetime(2027, 12, 17, 9, 0)}
        rule = {
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        expected = {
            20: "Before 20 Days",
            19: "Before 19 Days",
            10: "Before 10 Days",
            2: "Before 2 Days",
            1: "Before 1 Day",
            0: "On Expiry Date",
        }
        for remaining, wording in expected.items():
            with self.subTest(remaining=remaining):
                scheduled = item["expiry_date"] - timedelta(days=remaining)
                self.assertEqual(
                    scheduler_model._reminder_interval_text(
                        item,
                        rule,
                        scheduled,
                        "America/New_York",
                    ),
                    wording,
                )

    def test_monthly_and_expiry_wording_remain_unchanged(self):
        item = {"expiry_date": datetime(2027, 12, 17, 9, 0)}
        for rule_code, name in (
            ("3_MONTHS", "3 Months Before"),
            ("2_MONTHS", "2 Months Before"),
            ("1_MONTH", "1 Month Before"),
        ):
            rule = {
                "rule_code": rule_code,
                "name": name,
                "interval_unit": "months",
                "interval_value": {"3_MONTHS": 3, "2_MONTHS": 2, "1_MONTH": 1}[rule_code],
            }
            with self.subTest(rule_code=rule_code):
                self.assertEqual(
                    scheduler_model._reminder_interval_text(
                        item,
                        rule,
                        item["expiry_date"],
                        "America/New_York",
                    ),
                    name,
                )
        expiry_rule = {
            "rule_code": "EXPIRY_DAY",
            "name": "On Expiry Date",
            "interval_unit": "days",
            "interval_value": 0,
        }
        self.assertEqual(
            scheduler_model._reminder_interval_text(
                item,
                expiry_rule,
                item["expiry_date"],
                "America/New_York",
            ),
            "On Expiry Date",
        )

    def test_expiry_clock_is_preserved_for_all_rule_types(self):
        expiry = datetime(2027, 12, 17, 17, 45)
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": expiry,
        }
        rules = [
            {"id": 1, "rule_code": "3_MONTHS", "name": "3 Months Before", "interval_unit": "months", "interval_value": 3},
            {"id": 2, "rule_code": "2_MONTHS", "name": "2 Months Before", "interval_unit": "months", "interval_value": 2},
            {"id": 3, "rule_code": "1_MONTH", "name": "1 Month Before", "interval_unit": "months", "interval_value": 1},
            {"id": 4, "rule_code": "DAILY", "name": "Daily Reminder", "interval_unit": "days", "interval_value": 1},
            {"id": 5, "rule_code": "EXPIRY_DAY", "name": "On Expiry Date", "interval_unit": "days", "interval_value": 0},
        ]
        due = [
            (item, rule)
            for rule in rules
        ]
        configured = scheduler_model._apply_configured_execution_time(
            due,
            "America/New_York",
            time(6, 30),
        )
        for configured_item, rule in configured:
            with self.subTest(rule_code=rule["rule_code"]):
                scheduled = configured_item["_scheduled_at"]
                self.assertEqual(scheduled.time(), time(17, 45))

    def test_timezone_combination_and_retry_preserve_original_time(self):
        scheduled = scheduler_model._combine_scheduled_datetime(
            datetime(2027, 3, 14, 23, 59),
            "America/New_York",
            time(6, 30),
        )
        self.assertEqual(scheduled, datetime(2027, 3, 14, 23, 59))

        utc_value = datetime(
            2027,
            3,
            15,
            1,
            30,
            tzinfo=timezone.utc,
        )
        converted = scheduler_model._combine_scheduled_datetime(
            utc_value,
            "America/New_York",
            time(6, 30),
        )
        self.assertEqual(converted, datetime(2027, 3, 14, 21, 30))

        naive = datetime(2027, 3, 14, 23, 59)
        self.assertEqual(
            scheduler_model._combine_scheduled_datetime(
                naive,
                "America/New_York",
                time(6, 30),
            ),
            datetime(2027, 3, 14, 23, 59),
        )

        nonexistent = scheduler_model._combine_scheduled_datetime(
            datetime(2027, 3, 14, 12, 0),
            "America/New_York",
            time(2, 30),
        )
        self.assertEqual(nonexistent, datetime(2027, 3, 14, 12, 0))

        ambiguous = scheduler_model._combine_scheduled_datetime(
            datetime(2026, 11, 1, 12, 0),
            "America/New_York",
            time(1, 30),
        )
        self.assertEqual(ambiguous, datetime(2026, 11, 1, 12, 0))

        retry_date = date(2027, 11, 18)
        retry_time = time(6, 30)
        retry_datetime = datetime.combine(retry_date, retry_time)
        self.assertEqual(retry_datetime.date(), retry_date)
        self.assertEqual(retry_datetime.time(), retry_time)

    def test_historical_success_uses_actual_renewal_boundaries(self):
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "current-cycle",
        }
        legacy_row = {
            "renewal_cycle_id": "legacy-edit-cycle",
            "sent_at": datetime(2026, 12, 22, 10, 0),
            "created_at": datetime(2026, 12, 22, 9, 0),
        }
        boundaries = [{
            "previous_cycle_id": "previous-renewal-cycle",
            "new_cycle_id": "renewal-cycle",
            "confirmed_at": datetime(2026, 12, 23, 12, 0),
        }]

        self.assertTrue(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                legacy_row,
                [],
            )
        )
        self.assertFalse(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                legacy_row,
                boundaries,
            )
        )

        renewed_row = dict(
            legacy_row,
            renewal_cycle_id="renewal-cycle",
            sent_at=datetime(2026, 12, 23, 13, 0),
        )
        self.assertTrue(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                renewed_row,
                boundaries,
            )
        )

    def test_missing_timestamp_history_is_classified_conservatively(self):
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "current-cycle",
        }
        boundaries = [{
            "previous_cycle_id": "previous-renewal-cycle",
            "new_cycle_id": "renewal-cycle",
            "confirmed_at": datetime(2026, 12, 23, 12, 0),
        }]

        timestampless_unknown = {
            "renewal_cycle_id": "unknown-legacy-cycle",
            "sent_at": None,
            "delivered_at": None,
            "created_at": None,
        }
        timestampless_previous = {
            "renewal_cycle_id": "previous-renewal-cycle",
            "sent_at": None,
            "delivered_at": None,
            "created_at": None,
        }
        timestampless_latest = {
            "renewal_cycle_id": "renewal-cycle",
            "sent_at": None,
            "delivered_at": None,
            "created_at": None,
        }

        self.assertFalse(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                timestampless_unknown,
                boundaries,
            )
        )
        self.assertFalse(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                timestampless_previous,
                boundaries,
            )
        )
        self.assertTrue(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                timestampless_latest,
                boundaries,
            )
        )

    def test_multiple_renewal_boundaries_only_apply_current_lifecycle(self):
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-after-renewal-2",
        }
        boundaries = [
            {
                "previous_cycle_id": "cycle-before-renewal-1",
                "new_cycle_id": "cycle-after-renewal-1",
                "confirmed_at": datetime(2026, 12, 20, 12, 0),
            },
            {
                "previous_cycle_id": "cycle-after-renewal-1",
                "new_cycle_id": "cycle-after-renewal-2",
                "confirmed_at": datetime(2026, 12, 23, 12, 0),
            },
        ]

        before_latest_renewal = {
            "renewal_cycle_id": "unknown-between-renewals",
            "sent_at": datetime(2026, 12, 21, 12, 0),
            "delivered_at": None,
            "created_at": None,
        }
        after_latest_renewal = {
            "renewal_cycle_id": "unknown-current-lifecycle",
            "sent_at": datetime(2026, 12, 24, 12, 0),
            "delivered_at": None,
            "created_at": None,
        }

        self.assertFalse(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                before_latest_renewal,
                boundaries,
            )
        )
        self.assertTrue(
            scheduler_model._success_belongs_to_current_lifecycle(
                item,
                after_latest_renewal,
                boundaries,
            )
        )

    def test_pending_and_retrying_records_are_not_success_history(self):
        existing = {
            "id": 42,
            "item_record_id": 11,
            "reminder_rule_id": 3,
            "renewal_cycle_id": "cycle-1",
            "channel": "email",
            "status": "retrying",
            "scheduled_date": date(2026, 12, 1),
        }
        cursor = EmailFakeCursor(existing=existing)

        statuses = scheduler_model._get_existing_email_reminder_statuses(
            cursor,
            self.due,
        )

        self.assertEqual(statuses, {})

    def test_expiry_status_keys_include_scheduled_date_and_renewal_cycle(self):
        rule = {
            "id": 9,
            "rule_code": "EXPIRY_DAY",
            "interval_unit": "days",
            "interval_value": 0,
        }
        first = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "expiry_date": datetime(2026, 12, 23, 9, 0),
        }
        corrected = dict(
            first,
            expiry_date=datetime(2026, 12, 26, 15, 0),
        )
        same_day_time_correction = dict(
            first,
            expiry_date=datetime(2026, 12, 23, 15, 0),
        )

        first_key = scheduler_model._reminder_status_key(first, rule)
        corrected_key = scheduler_model._reminder_status_key(corrected, rule)
        time_correction_key = scheduler_model._reminder_status_key(
            same_day_time_correction,
            rule,
        )

        self.assertNotEqual(first_key, corrected_key)
        self.assertEqual(first_key, time_correction_key)

    def test_daily_status_keys_include_date_and_renewal_cycle(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        first = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "_scheduled_at": datetime(2027, 11, 18, 9, 0),
        }
        second = dict(first, _scheduled_at=datetime(2027, 11, 19, 9, 0))
        other_cycle = dict(
            first,
            renewal_cycle_id="cycle-2",
            _scheduled_at=datetime(2027, 11, 18, 9, 0),
        )

        first_key = scheduler_model._reminder_status_key(first, rule)
        second_key = scheduler_model._reminder_status_key(second, rule)
        cycle_key = scheduler_model._reminder_status_key(other_cycle, rule)

        self.assertNotEqual(first_key, second_key)
        self.assertNotEqual(first_key, cycle_key)

    def test_daily_automatic_partition_treats_each_date_separately(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        first = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "_scheduled_at": datetime(2026, 12, 1, 9, 0),
        }
        second = dict(
            first,
            _scheduled_at=datetime(2026, 12, 2, 9, 0),
        )
        due = [(first, rule), (second, rule)]
        now = datetime(2026, 12, 2, 9, 0)
        first_key = scheduler_model._reminder_status_key(first, rule)
        existing = {
            first_key: {
                "status": "sent",
                "attempt_count": 1,
            }
        }

        current, missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                due,
                now,
                existing,
                "America/New_York",
                timedelta(minutes=1440),
            )
        )

        self.assertEqual([item["_scheduled_at"].date() for item, _ in current], [
            date(2026, 12, 2),
        ])
        self.assertEqual(missed, [])

    def test_duplicate_daily_date_does_not_enter_retry_partition(self):
        rule = {
            "id": 4,
            "rule_code": "DAILY",
            "interval_unit": "days",
            "interval_value": 1,
        }
        item = {
            "item_record_id": 11,
            "renewal_cycle_id": "cycle-1",
            "_scheduled_at": datetime(2026, 12, 1, 9, 0),
        }
        key = scheduler_model._reminder_status_key(item, rule)
        existing = {
            key: {
                "status": "retrying",
                "attempt_count": 1,
            }
        }

        current, missed = (
            scheduler_model._partition_automatic_email_due_reminders(
                [(item, rule)],
                datetime(2026, 12, 1, 9, 0),
                existing,
                "America/New_York",
                timedelta(minutes=1440),
            )
        )

        self.assertEqual(current, [])
        self.assertEqual(missed, [])


if __name__ == "__main__":
    unittest.main()
