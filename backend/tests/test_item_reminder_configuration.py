import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo


os.environ.update({
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
})

import models.item_model as item_model
import models.scheduler_model as scheduler_model
from routes.item_routes import _validate_item_payload


RULE_CODES = [
    "6_MONTHS",
    "5_MONTHS",
    "4_MONTHS",
    "3_MONTHS",
    "2_MONTHS",
    "1_MONTH",
    "DAILY",
    "EXPIRY_DAY",
]


def valid_item_payload():
    return {
        "item_name": "Trade License",
        "category": "Licenses",
        "company_id": 3,
        "employee_id": None,
        "issue_date": "2026-01-01T09:00:00",
        "expiry_date": "2027-03-30T16:30:00",
        "reminder_rule_codes": ["6_MONTHS", "DAILY"],
        "reminder_time": "09:00",
        "notification_channels": ["email", "slack"],
        "recipient_ids": ["19", 20],
    }


class ConfigurationCursor:
    def __init__(self, *, recipient_company_id=3):
        self.queries = []
        self.result = []
        self.recipient_company_id = recipient_company_id

    def execute(self, query, params=()):
        normalized = " ".join(query.lower().split())
        self.queries.append((normalized, params))
        if "select id, rule_code from reminder_rules" in normalized:
            self.result = [
                {"id": index, "rule_code": code}
                for index, code in enumerate(params, start=1)
            ]
        elif "select id, company_id, status from recipients" in normalized:
            self.result = [
                {
                    "id": recipient_id,
                    "company_id": self.recipient_company_id,
                    "status": "active",
                }
                for recipient_id in params
            ]
        else:
            self.result = []

    def fetchall(self):
        return self.result


class ItemReminderConfigurationTests(unittest.TestCase):
    def test_item_payload_accepts_independent_eight_rule_configuration(self):
        parsed = _validate_item_payload(valid_item_payload())

        self.assertEqual(
            parsed["reminder_configuration"],
            {
                "reminder_rule_codes": ["6_MONTHS", "DAILY"],
                "reminder_time": "09:00:00",
                "notification_channels": ["email", "slack"],
                "recipient_ids": [19, 20],
            },
        )

    def test_item_payload_rejects_unknown_or_duplicate_rules_and_channels(self):
        for field, value in (
            ("reminder_rule_codes", ["14_DAYS"]),
            ("reminder_rule_codes", ["DAILY", "DAILY"]),
            ("notification_channels", ["email", "sms"]),
            ("notification_channels", ["slack", "slack"]),
        ):
            with self.subTest(field=field, value=value):
                payload = valid_item_payload()
                payload[field] = value
                with self.assertRaises(ValueError):
                    _validate_item_payload(payload)

    def test_saved_rules_recipients_and_channels_are_scoped_to_the_item(self):
        cursor = ConfigurationCursor()
        configuration = {
            "reminder_rule_codes": ["6_MONTHS", "DAILY"],
            "reminder_time": "09:00:00",
            "notification_channels": ["email", "slack"],
            "recipient_ids": [19, 20],
        }

        item_model._save_item_reminder_configuration(
            cursor,
            41,
            3,
            configuration,
        )

        inserts = [
            params
            for query, params in cursor.queries
            if query.startswith("insert into item_reminder_rules")
        ]
        recipient_inserts = [
            params
            for query, params in cursor.queries
            if query.startswith("insert into item_reminder_recipients")
        ]
        settings = next(
            params
            for query, params in cursor.queries
            if query.startswith("insert into item_reminder_settings")
        )
        self.assertEqual(settings, (41, datetime.strptime("09:00:00", "%H:%M:%S").time(), 1, 1))
        self.assertEqual(inserts, [(41, 1), (41, 2)])
        self.assertEqual(recipient_inserts, [(41, 19), (41, 20)])
        self.assertTrue(all(params[0] == 41 for params in inserts + recipient_inserts))

    def test_recipient_from_another_company_is_rejected(self):
        cursor = ConfigurationCursor(recipient_company_id=9)

        with self.assertRaisesRegex(ValueError, "active and belong"):
            item_model._save_item_reminder_configuration(
                cursor,
                41,
                3,
                {"recipient_ids": [19]},
            )

    def test_scheduler_generates_only_selected_rule_and_honors_item_time(self):
        item = {
            "item_record_id": 41,
            "item_name": "Trade License",
            "expiry_date": datetime(2027, 3, 30, 16, 30),
            "created_at": datetime(2026, 1, 1, 8, 0),
            "renewal_cycle_id": "cycle-1",
            "reminder_rule_ids": {1},
            "reminder_time": "09:00:00",
        }
        rules = [
            {
                "id": index,
                "rule_code": code,
                "name": code,
                "interval_unit": "months",
                "interval_value": 7 - index,
            }
            for index, code in enumerate(
                ("6_MONTHS", "5_MONTHS", "4_MONTHS", "3_MONTHS", "2_MONTHS", "1_MONTH"),
                start=1,
            )
        ]
        now = datetime(
            2026,
            9,
            30,
            9,
            1,
            tzinfo=ZoneInfo("America/New_York"),
        )

        due = scheduler_model._expand_due_reminders(
            [item],
            rules,
            now,
            execution_time=datetime.strptime("09:00", "%H:%M").time(),
        )

        self.assertEqual([rule["rule_code"] for _, rule in due], ["6_MONTHS"])
        configured_due = scheduler_model._apply_configured_execution_time(
            due,
            "America/New_York",
            execution_time=None,
        )
        self.assertEqual(
            scheduler_model._scheduled_datetime_for(*configured_due[0]),
            datetime(2026, 9, 30, 9, 0),
        )

    def test_items_with_different_selected_rules_are_independent(self):
        first_item = {
            "item_record_id": 41,
            "expiry_date": datetime(2027, 3, 30, 16, 30),
            "created_at": datetime(2026, 1, 1, 8, 0),
            "renewal_cycle_id": "cycle-1",
            "reminder_rule_ids": {1},
        }
        second_item = {
            **first_item,
            "item_record_id": 42,
            "reminder_rule_ids": {2},
        }
        rules = [
            {
                "id": 1,
                "rule_code": "6_MONTHS",
                "name": "6 Months Before",
                "interval_unit": "months",
                "interval_value": 6,
            },
            {
                "id": 2,
                "rule_code": "5_MONTHS",
                "name": "5 Months Before",
                "interval_unit": "months",
                "interval_value": 5,
            },
        ]

        due = scheduler_model._expand_due_reminders(
            [first_item, second_item],
            rules,
            datetime(2026, 11, 1, 9, 0),
        )

        self.assertEqual(
            {
                item["item_record_id"]: rule["rule_code"]
                for item, rule in due
            },
            {41: "6_MONTHS", 42: "5_MONTHS"},
        )

    def test_daily_rule_preserves_later_eligible_occurrences(self):
        item = {
            "item_record_id": 41,
            "item_name": "Trade License",
            "expiry_date": datetime(2027, 3, 30, 16, 30),
            "created_at": datetime(2027, 3, 1, 8, 0),
            "renewal_cycle_id": "cycle-1",
            "reminder_rule_ids": {7},
            "reminder_time": "09:00",
        }
        daily_rule = {
            "id": 7,
            "rule_code": "DAILY",
            "name": "Daily Reminder",
            "interval_unit": "days",
            "interval_value": 1,
        }
        now = datetime(
            2027,
            3,
            5,
            9,
            0,
            tzinfo=ZoneInfo("America/New_York"),
        )

        due = scheduler_model._expand_due_reminders(
            [item],
            [daily_rule],
            now,
        )

        scheduled_dates = [
            scheduler_model._scheduled_datetime_for(due_item, rule).date()
            for due_item, rule in due
        ]
        self.assertEqual(scheduled_dates[0].isoformat(), "2027-03-01")
        self.assertEqual(scheduled_dates[-1].isoformat(), "2027-03-05")
        self.assertTrue(all(day.isoformat() >= "2027-03-01" for day in scheduled_dates))

    def test_item_configuration_guard_blocks_disabled_channel(self):
        reservation = {
            "item": {
                "item_record_id": 41,
                "email_recipient_id": 19,
                "slack_recipient_id": 19,
            },
            "rule": {"id": 7},
            "recipient_id": 19,
        }
        for channel, settings, expected_detail in (
            (
                "email",
                {"email_enabled": 0, "slack_enabled": 1},
                "Email is disabled",
            ),
            (
                "slack",
                {"email_enabled": 1, "slack_enabled": 0},
                "Slack is disabled",
            ),
        ):
            with self.subTest(channel=channel):
                cursor = Mock()
                cursor.fetchone.return_value = settings

                error = scheduler_model._get_item_configuration_delivery_error(
                    cursor,
                    reservation,
                    channel,
                )

                self.assertEqual(
                    error["code"],
                    "item_configuration_changed",
                )
                self.assertIn(expected_detail, error["detail"])
                self.assertIn("FOR UPDATE", cursor.execute.call_args.args[0])
                self.assertEqual(cursor.execute.call_count, 1)

    def test_item_configuration_guard_blocks_removed_rule_and_recipient(self):
        reservation = {
            "item": {
                "item_record_id": 41,
                "email_recipient_id": 19,
                "slack_recipient_id": 19,
            },
            "rule": {"id": 7},
            "recipient_id": 19,
        }
        for channel in ("email", "slack"):
            with self.subTest(channel=channel):
                settings = {"email_enabled": 1, "slack_enabled": 1}

                removed_rule_cursor = Mock()
                removed_rule_cursor.fetchone.side_effect = [settings, None]
                rule_error = scheduler_model._get_item_configuration_delivery_error(
                    removed_rule_cursor,
                    reservation,
                    channel,
                )
                self.assertEqual(
                    rule_error["code"],
                    "item_configuration_changed",
                )
                self.assertIn(
                    "rule is no longer selected",
                    rule_error["detail"],
                )

                removed_recipient_cursor = Mock()
                removed_recipient_cursor.fetchone.side_effect = [
                    settings,
                    {"reminder_rule_id": 7},
                    None,
                ]
                recipient_error = scheduler_model._get_item_configuration_delivery_error(
                    removed_recipient_cursor,
                    reservation,
                    channel,
                )
                self.assertEqual(
                    recipient_error["code"],
                    "item_configuration_changed",
                )
                self.assertIn(
                    "recipient is no longer selected",
                    recipient_error["detail"],
                )

    def test_migration_keeps_existing_records_and_backfills_only_old_rules(self):
        migration = Path(
            __file__
        ).resolve().parents[1] / "migrations" / "20261222_item_reminder_configuration.sql"
        sql = migration.read_text(encoding="utf-8")
        fresh_schema = Path(__file__).resolve().parents[1] / "SQL.sql"
        fresh_schema_sql = fresh_schema.read_text(encoding="utf-8").lower()

        for table in (
            "item_reminder_settings",
            "item_reminder_rules",
            "item_reminder_recipients",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", sql)
        for code in RULE_CODES:
            if code in {"6_MONTHS", "5_MONTHS", "4_MONTHS"}:
                self.assertIn(code, sql)
        self.assertIn("INSERT IGNORE INTO item_reminder_settings", sql)
        self.assertIn("INSERT IGNORE INTO item_reminder_rules", sql)
        self.assertIn("INSERT IGNORE INTO item_reminder_recipients", sql)
        self.assertNotIn("alter table reminder_log_attempts", sql.lower())
        self.assertIn("validation_status", sql.lower())
        self.assertEqual(
            scheduler_model.SUPPORTED_REMINDER_RULES,
            {
                "6_MONTHS": ("6 Months Before", "months", 6),
                "5_MONTHS": ("5 Months Before", "months", 5),
                "4_MONTHS": ("4 Months Before", "months", 4),
                "3_MONTHS": ("3 Months Before", "months", 3),
                "2_MONTHS": ("2 Months Before", "months", 2),
                "1_MONTH": ("1 Month Before", "months", 1),
                "DAILY": ("Daily Reminder", "days", 1),
                "EXPIRY_DAY": ("On Expiry Date", "days", 0),
            },
        )
        for code, (name, unit, interval) in scheduler_model.SUPPORTED_REMINDER_RULES.items():
            self.assertIn(code, sql)
            self.assertIn(name, sql)
            self.assertIn(f"'{unit}'", sql)
            self.assertIn(str(interval), sql)
        attempts_schema = fresh_schema_sql.split(
            "create table if not exists reminder_log_attempts",
            1,
        )[1].split(");", 1)[0]
        self.assertIn("'skipped'", attempts_schema)
        self.assertNotIn("DELETE FROM reminder_log", sql.upper())
        self.assertNotIn("UPDATE reminder_log", sql.upper())


if __name__ == "__main__":
    unittest.main()
