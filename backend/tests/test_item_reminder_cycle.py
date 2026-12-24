import os
import unittest
import uuid
from datetime import date, datetime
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
}
os.environ.update(TEST_ENV)

import models.item_model as item_model
from routes.item_routes import _validate_item_payload


def item_record(
    expiry_date,
    employee_id=2,
    company_id=3,
    cycle_id="cycle-current",
):
    return {
        "id": 11,
        "item_id": "CERT-11",
        "item_name": "Certificate",
        "category": "Certificate",
        "company_id": company_id,
        "employee_id": employee_id,
        "issue_date": date(2025, 1, 1),
        "expiry_date": expiry_date,
        "renewal_cycle_id": cycle_id,
    }


class ItemReminderCycleTests(unittest.TestCase):
    def test_company_validation_supports_legacy_and_active_company_schemas(self):
        for columns, should_filter_active in (
            ({"id", "company_name"}, False),
            ({"id", "company_name", "is_active"}, True),
        ):
            with self.subTest(columns=columns):
                cursor = Mock()
                cursor.fetchall.return_value = [
                    {"Field": column}
                    for column in columns
                ]
                cursor.fetchone.return_value = {"id": 3}

                item_model._require_company(cursor, 3, active_only=True)

                company_query = cursor.execute.call_args_list[-1].args[0]
                self.assertEqual(
                    "is_active = 1" in company_query,
                    should_filter_active,
                )

    def test_item_requires_company_but_allows_no_employee(self):
        payload = {
            "item_name": "Certificate",
            "category": "Certificate",
            "company_id": "3",
            "employee_id": None,
            "issue_date": "2025-01-01",
            "expiry_date": "2026-12-01",
        }
        item = _validate_item_payload(payload)

        self.assertEqual(item["company_id"], 3)
        self.assertIsNone(item["employee_id"])

    def test_item_payload_without_company_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "company_id must be"):
            _validate_item_payload({
                "item_name": "Certificate",
                "category": "Certificate",
                "employee_id": None,
                "issue_date": "2025-01-01",
                "expiry_date": "2026-12-01",
            })

    def update_item(
        self,
        existing,
        updated,
        employee_id=2,
        company_id=None,
        expiry_date=None,
    ):
        cursor = Mock()
        connection = Mock()
        connection.cursor.return_value = cursor
        with patch.object(item_model, "_get_connection", return_value=connection):
            with patch.object(
                item_model,
                "_fetch_item",
                side_effect=[existing, updated],
            ):
                with patch.object(item_model, "_require_employee"):
                    with patch.object(
                        item_model,
                        "record_activity",
                    ) as record_activity:
                        item_model.update_item(
                            11,
                            "Certificate",
                            "Certificate",
                            (
                                existing.get("company_id", 3)
                                if company_id is None
                                else company_id
                            ),
                            employee_id,
                            date(2025, 1, 1),
                            expiry_date or existing["expiry_date"],
                            admin_id=7,
                        )
        self.record_activity = record_activity
        return cursor, connection

    def test_new_item_starts_with_a_renewal_cycle_id(self):
        cursor = Mock()
        cursor.lastrowid = 11
        connection = Mock()
        connection.cursor.return_value = cursor
        cycle_id = uuid.UUID("11111111-2222-3333-4444-555555555555")
        created_item = item_record(
            date(2026, 12, 1),
            cycle_id=str(cycle_id),
        )

        with patch.object(item_model, "_get_connection", return_value=connection):
            with patch.object(item_model, "_require_company"):
                with patch.object(item_model, "_require_employee"):
                    with patch.object(
                        item_model,
                        "_fetch_item",
                        return_value=created_item,
                    ):
                        with patch.object(item_model, "record_activity"):
                            with patch.object(
                                item_model.uuid,
                                "uuid4",
                                return_value=cycle_id,
                            ):
                                result = item_model.add_item(
                                    "Certificate",
                                    "Certificate",
                                    3,
                                    2,
                                    date(2025, 1, 1),
                                    date(2026, 12, 1),
                                    item_code="CERT-11",
                                    admin_id=7,
                                )

        self.assertTrue(any(
            "renewal_cycle_id" in call.args[0]
            and "INSERT INTO items" in call.args[0]
            for call in cursor.execute.call_args_list
        ))
        insert_call = next(
            call
            for call in cursor.execute.call_args_list
            if "INSERT INTO items" in call.args[0]
        )
        self.assertEqual(insert_call.args[1][7], str(cycle_id))
        self.assertEqual(result["renewal_cycle_id"], str(cycle_id))
        connection.commit.assert_called_once_with()

    def test_expiry_date_change_preserves_the_existing_cycle_id(self):
        existing = item_record(date(2026, 12, 1))
        updated = item_record(date(2027, 1, 1))

        with patch.object(item_model.uuid, "uuid4") as generate_cycle:
            cursor, connection = self.update_item(
                existing,
                updated,
                expiry_date=date(2027, 1, 1),
            )

        update_call = cursor.execute.call_args
        self.assertIn("renewal_cycle_id = %s", update_call.args[0])
        self.assertEqual(update_call.args[1][6], "cycle-current")
        generate_cycle.assert_not_called()
        connection.commit.assert_called_once_with()

    def test_expiry_time_change_preserves_the_existing_cycle_id(self):
        existing = item_record(datetime(2026, 12, 1, 9, 0))
        updated = item_record(datetime(2026, 12, 1, 15, 0))

        with patch.object(item_model.uuid, "uuid4") as generate_cycle:
            cursor, connection = self.update_item(
                existing,
                updated,
                expiry_date=datetime(2026, 12, 1, 15, 0),
            )

        self.assertEqual(cursor.execute.call_args.args[1][6], "cycle-current")
        generate_cycle.assert_not_called()
        connection.commit.assert_called_once_with()

    def test_employee_change_preserves_the_expiry_schedule_cycle(self):
        existing = item_record(date(2026, 12, 1), employee_id=2)
        updated = item_record(date(2026, 12, 1), employee_id=3)

        with patch.object(item_model.uuid, "uuid4") as generate_cycle:
            cursor, _connection = self.update_item(
                existing,
                updated,
                employee_id=3,
            )

        self.assertEqual(cursor.execute.call_args.args[1][6], "cycle-current")
        generate_cycle.assert_not_called()

    def test_company_change_preserves_the_expiry_schedule_cycle(self):
        existing = item_record(date(2026, 12, 1), company_id=3)
        updated = item_record(date(2026, 12, 1), company_id=4)

        with patch.object(item_model.uuid, "uuid4") as generate_cycle:
            cursor, _connection = self.update_item(
                existing,
                updated,
                company_id=4,
            )

        self.assertEqual(cursor.execute.call_args.args[1][6], "cycle-current")
        generate_cycle.assert_not_called()

    def test_multiple_expiry_edits_preserve_the_existing_schedule_cycle(self):
        first_cursor = Mock()
        second_cursor = Mock()
        existing_cycle = "cycle-current"

        with patch.object(
            item_model,
            "_get_connection",
            side_effect=[
                Mock(cursor=Mock(return_value=first_cursor)),
                Mock(cursor=Mock(return_value=second_cursor)),
            ],
        ):
            with patch.object(
                item_model,
                "_fetch_item",
                side_effect=[
                    item_record(date(2026, 12, 1)),
                    item_record(date(2027, 1, 1), cycle_id=existing_cycle),
                    item_record(date(2027, 1, 1), cycle_id=existing_cycle),
                    item_record(date(2027, 2, 1), cycle_id=existing_cycle),
                ],
            ):
                with patch.object(item_model, "_require_company"):
                    with patch.object(item_model, "_require_employee"):
                        with patch.object(item_model, "record_activity"):
                            with patch.object(
                                item_model.uuid,
                                "uuid4",
                            ) as generate_cycle:
                                item_model.update_item(
                                    11,
                                    "Certificate",
                                    "Certificate",
                                    3,
                                    2,
                                    date(2025, 1, 1),
                                    date(2027, 1, 1),
                                )
                                item_model.update_item(
                                    11,
                                    "Certificate",
                                    "Certificate",
                                    3,
                                    2,
                                    date(2025, 1, 1),
                                    date(2027, 2, 1),
                                )

        generate_cycle.assert_not_called()
        self.assertEqual(
            first_cursor.execute.call_args.args[1][6],
            existing_cycle,
        )
        self.assertEqual(
            second_cursor.execute.call_args.args[1][6],
            existing_cycle,
        )

    def test_update_preserves_company_and_allows_no_employee(self):
        existing = item_record(date(2026, 12, 1), employee_id=None)
        updated = item_record(date(2026, 12, 1), employee_id=None)
        cursor, connection = self.update_item(
            existing,
            updated,
            employee_id=None,
        )

        update_values = cursor.execute.call_args.args[1]
        self.assertEqual(update_values[2], 3)
        self.assertIsNone(update_values[3])
        connection.commit.assert_called_once_with()

    def test_unchanged_employee_and_expiry_preserve_cycle_id(self):
        existing = item_record(date(2026, 12, 1), cycle_id=None)
        updated = item_record(date(2026, 12, 1), cycle_id=None)
        cursor, _connection = self.update_item(existing, updated)

        self.assertIsNone(cursor.execute.call_args.args[1][6])

    def test_serialized_unchanged_expiry_does_not_reset_schedule(self):
        existing = item_record("2026-12-01T00:00:00")
        updated = item_record(date(2026, 12, 1))

        with patch.object(item_model.uuid, "uuid4") as generate_cycle:
            self.update_item(existing, updated)

        generate_cycle.assert_not_called()
        self.record_activity.assert_not_called()

    def test_unrelated_item_edit_does_not_mark_expiry_schedule_changed(self):
        existing = item_record(date(2026, 12, 1))
        existing["item_name"] = "Old name"
        updated = item_record(date(2026, 12, 1))

        with patch.object(item_model.uuid, "uuid4") as generate_cycle:
            self.update_item(existing, updated)

        generate_cycle.assert_not_called()
        details = self.record_activity.call_args.kwargs["details"]
        self.assertEqual(details["changed_fields"], ["item_name"])
        self.assertNotIn("expiry_schedule_changed", details)

    def test_expiry_schedule_edit_marks_activity(self):
        existing = item_record(date(2026, 12, 1))
        updated = item_record(date(2027, 1, 1))

        self.update_item(existing, updated, expiry_date=date(2027, 1, 1))

        details = self.record_activity.call_args.kwargs["details"]
        self.assertTrue(details["expiry_schedule_changed"])

    def test_expiry_time_edit_marks_activity(self):
        existing = item_record(datetime(2026, 12, 1, 10, 30))
        updated = item_record(datetime(2026, 12, 1, 11, 30))

        self.update_item(
            existing,
            updated,
            expiry_date=datetime(2026, 12, 1, 11, 30),
        )

        details = self.record_activity.call_args.kwargs["details"]
        self.assertTrue(details["expiry_schedule_changed"])

    def test_expiry_date_and_time_edit_together_marks_activity(self):
        existing = item_record(datetime(2026, 12, 1, 10, 30))
        updated = item_record(datetime(2027, 1, 1, 11, 30))

        self.update_item(
            existing,
            updated,
            expiry_date=datetime(2027, 1, 1, 11, 30),
        )

        details = self.record_activity.call_args.kwargs["details"]
        self.assertTrue(details["expiry_schedule_changed"])


if __name__ == "__main__":
    unittest.main()
