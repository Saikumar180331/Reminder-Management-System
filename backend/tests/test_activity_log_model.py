import json
import unittest
from datetime import date
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

from mysql.connector import ProgrammingError

import models.activity_log_model as activity_log_model
from models.activity_log_model import (
    _ACTIVITY_EVENTS_SQL,
    ActivityLogQueryError,
    _date_range_bounds,
    _serialize_event,
    _sanitize_details,
    record_activity,
    reset_activity_logs,
)


class ActivityLogModelTests(unittest.TestCase):
    def test_date_range_accounts_for_daylight_saving_transitions(self):
        start, end = _date_range_bounds(
            {"start_date": date(2026, 3, 8), "end_date": date(2026, 3, 8)},
            ZoneInfo("America/New_York"),
        )

        self.assertEqual(end - start, 23 * 60 * 60 * 1000)

    def test_details_exclude_unapproved_payloads(self):
        details = _sanitize_details({
            "fields": ["timezone", "date_format"],
            "message_snapshot": "template body",
            "recipient_snapshot": "private address",
            "provider_message_id": "provider-id",
        })

        self.assertEqual(
            details,
            {
                "fields": ["timezone", "date_format"],
                "provider_message_id": "provider-id",
            },
        )

    def test_email_skip_diagnostics_are_sanitized(self):
        details = _sanitize_details({
            "application_email_enabled": True,
            "catch_up_window_minutes": 1440,
            "skipped_reasons": [
                "No active recipient is assigned.",
                {"unexpected": "discard this"},
            ],
            "skipped_reminders": [
                {
                    "itemId": 12,
                    "itemName": "Certificate",
                    "ruleName": "30 Day",
                    "reason": "Email is disabled.",
                    "recipient_snapshot": "private@example.com",
                },
                "unexpected",
            ],
        })

        self.assertEqual(
            details,
            {
                "application_email_enabled": True,
                "catch_up_window_minutes": 1440,
                "skipped_reasons": ["No active recipient is assigned."],
                "skipped_reminders": [{
                    "itemId": 12,
                    "itemName": "Certificate",
                    "ruleName": "30 Day",
                    "reason": "Email is disabled.",
                }],
            },
        )

    def test_event_query_does_not_read_sensitive_reminder_payloads(self):
        for field in (
            "message_snapshot",
            "recipient_snapshot",
            "password_hash",
            "provider_message_id",
        ):
            self.assertNotIn(field, _ACTIVITY_EVENTS_SQL)

    def test_activity_log_query_includes_reminder_delivery_records(self):
        self.assertIn("FROM activity_logs AS al", _ACTIVITY_EVENTS_SQL)
        self.assertIn("Email Reminder Attempt", _ACTIVITY_EVENTS_SQL)
        self.assertIn("Slack Reminder Attempt", _ACTIVITY_EVENTS_SQL)
        self.assertIn("UNION ALL", _ACTIVITY_EVENTS_SQL)
        self.assertIn("FROM reminder_log AS rl", _ACTIVITY_EVENTS_SQL)
        self.assertIn("CONCAT('R-', rl.id) AS id", _ACTIVITY_EVENTS_SQL)
        self.assertIn("rl.status AS notification_status", _ACTIVITY_EVENTS_SQL)
        self.assertIn("rl.error_message AS failure_reason", _ACTIVITY_EVENTS_SQL)
        self.assertIn("CAST(rl.scheduled_time AS CHAR)", _ACTIVITY_EVENTS_SQL)
        self.assertNotIn("%s", _ACTIVITY_EVENTS_SQL)

    def test_activity_query_errors_retain_only_operation_and_driver_error(self):
        cursor = Mock()
        database_error = ProgrammingError(
            "Not enough parameters for the SQL statement"
        )
        cursor.execute.side_effect = database_error

        with self.assertRaises(ActivityLogQueryError) as raised:
            activity_log_model._execute_activity_query(
                cursor,
                "fetch_page_records",
                "SELECT %s",
                (1,),
            )

        self.assertEqual(raised.exception.operation, "fetch_page_records")
        self.assertIs(raised.exception.database_error, database_error)

    def test_record_activity_uses_parameterized_insert(self):
        class Cursor:
            def execute(self, query, values):
                self.query = query
                self.values = values

        cursor = Cursor()
        record_activity(
            cursor,
            9,
            "Items",
            "Item Added",
            "Added an item.",
            entity_type="item",
            entity_id=12,
            item_record_id=12,
            details={"changed_fields": ["item_name"]},
        )

        self.assertIn("VALUES (%s, %s, %s", cursor.query)
        self.assertEqual(cursor.values[0:6], (9, "Items", "Item Added", "Added an item.", "item", "12"))
        self.assertEqual(json.loads(cursor.values[-1]), {"changed_fields": ["item_name"]})

    def test_scheduler_aggregate_details_are_persisted_and_returned_safely(self):
        aggregate_details = {
            "delivery_channel": "slack",
            "eligible_reminders": 5,
            "sent": 3,
            "failed": 1,
            "skipped": 1,
            "recovered_pending": 2,
            "message_snapshot": "private message contents",
            "recipient_snapshot": "private recipient",
            "authorization": "secret",
            "unapproved_field": "discard this",
        }

        class Cursor:
            def execute(self, query, values):
                self.query = query
                self.values = values

        cursor = Cursor()
        record_activity(
            cursor,
            9,
            "Scheduler",
            "Slack Reminder Delivery Run",
            "Run summary.",
            entity_type="scheduler_run",
            entity_id=77,
            scheduler_run_id=77,
            details=aggregate_details,
        )

        persisted = json.loads(cursor.values[-1])
        self.assertEqual(
            {key: persisted[key] for key in aggregate_details if key in persisted},
            {key: value for key, value in aggregate_details.items()},
        )
        returned = _serialize_event({"details": persisted})["details"]
        for field in (
            "delivery_channel",
            "eligible_reminders",
            "sent",
            "failed",
            "skipped",
            "recovered_pending",
        ):
            self.assertEqual(returned[field], aggregate_details[field])
        for field in (
            "message_snapshot",
            "recipient_snapshot",
            "authorization",
            "unapproved_field",
        ):
            self.assertNotIn(field, returned)

    def test_reset_deletes_only_activity_records_and_commits(self):
        cursor = Mock()
        cursor.rowcount = 3
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(
            activity_log_model,
            "_get_connection",
            return_value=connection,
        ):
            deleted_count = reset_activity_logs()

        self.assertEqual(deleted_count, 3)
        cursor.execute.assert_called_once_with("DELETE FROM activity_logs")
        connection.commit.assert_called_once_with()
        connection.rollback.assert_not_called()
        cursor.close.assert_called_once_with()
        connection.close.assert_called_once_with()

    def test_reset_rolls_back_and_surfaces_database_errors(self):
        cursor = Mock()
        cursor.execute.side_effect = RuntimeError("delete failed")
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(
            activity_log_model,
            "_get_connection",
            return_value=connection,
        ):
            with self.assertRaisesRegex(RuntimeError, "delete failed"):
                reset_activity_logs()

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()
        cursor.close.assert_called_once_with()
        connection.close.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
