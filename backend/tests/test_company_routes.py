import os
import unittest
from unittest.mock import Mock, patch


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

from models import company_model
from models.company_model import CompanyInUseError, DuplicateCompanyError
from routes.company_routes import _validate_payload


class CompanyRouteTests(unittest.TestCase):
    def test_company_payload_normalizes_name_and_destination(self):
        fields = _validate_payload({
            "company_name": "  Example Corporation  ",
            "slack_channel": " C123 ",
            "active": False,
        })
        self.assertEqual(fields, {
            "company_name": "Example Corporation",
            "slack_channel": "C123",
            "is_active": False,
        })

    def test_company_payload_rejects_empty_or_non_boolean_fields(self):
        with self.assertRaisesRegex(ValueError, "company_name is required"):
            _validate_payload({"company_name": "  "}, create=True)
        with self.assertRaisesRegex(ValueError, "active must be a boolean"):
            _validate_payload({"active": 1})

    def test_duplicate_name_check_uses_case_insensitive_comparison(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"id": 2}
        with self.assertRaises(DuplicateCompanyError):
            company_model._ensure_unique_name(cursor, "example corporation")
        self.assertIn(
            "LOWER(TRIM(company_name)) = LOWER(%s)",
            cursor.execute.call_args.args[0],
        )

    def test_company_options_support_legacy_schema_without_optional_columns(self):
        cursor = Mock()
        cursor.fetchall.side_effect = [
            [{"Field": "id"}, {"Field": "company_name"}],
            [{
                "id": 3,
                "company_name": "Example Corporation",
                "slack_channel": None,
                "is_active": 1,
            }],
        ]
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(company_model, "_get_connection", return_value=connection):
            companies = company_model.get_all_companies(active_only=True)

        query = cursor.execute.call_args.args[0]
        self.assertIn("NULL AS slack_channel", query)
        self.assertIn("1 AS is_active", query)
        self.assertNotIn("WHERE is_active = 1", query)
        self.assertEqual(companies[0]["id"], 3)
        self.assertTrue(companies[0]["active"])

    def test_company_options_respect_active_flag_when_schema_has_it(self):
        cursor = Mock()
        cursor.fetchall.side_effect = [
            [
                {"Field": "id"},
                {"Field": "company_name"},
                {"Field": "slack_channel"},
                {"Field": "is_active"},
            ],
            [{
                "id": 3,
                "company_name": "Example Corporation",
                "slack_channel": "C123",
                "is_active": 1,
            }],
        ]
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(company_model, "_get_connection", return_value=connection):
            companies = company_model.get_all_companies(active_only=True)

        query = cursor.execute.call_args.args[0]
        self.assertIn("WHERE is_active = 1", query)
        self.assertEqual(companies[0]["slack_channel"], "C123")
        self.assertTrue(companies[0]["active"])

    def test_delete_is_blocked_when_company_is_assigned_to_items(self):
        cursor = Mock()
        cursor.fetchone.side_effect = [
            {
                "id": 3,
                "company_name": "Example Corporation",
                "slack_channel": None,
                "is_active": 1,
            },
            {"item_count": 1},
        ]
        connection = Mock()
        connection.cursor.return_value = cursor
        with patch.object(company_model, "_get_connection", return_value=connection):
            with self.assertRaises(CompanyInUseError):
                company_model.delete_company(3)

        connection.rollback.assert_called_once_with()
        self.assertFalse(any(
            "DELETE FROM companies" in call.args[0]
            for call in cursor.execute.call_args_list
        ))


if __name__ == "__main__":
    unittest.main()
