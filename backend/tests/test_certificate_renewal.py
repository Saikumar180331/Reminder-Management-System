import os
import unittest
from datetime import date, datetime
from unittest.mock import patch

from models.renewal_model import calculate_new_expiry
from models.slack_service import send_slack_message


class CertificateRenewalTest(unittest.TestCase):
    def test_extend_existing_expiry_by_configured_years(self):
        item = {
            "expiry_date": date(2027, 1, 1),
            "renewal_duration_years": 1,
            "issue_date": date(2026, 1, 1),
        }
        new_expiry, duration = calculate_new_expiry(
            item,
            "extend_existing_expiry",
        )
        self.assertEqual(new_expiry, datetime(2028, 1, 1))
        self.assertEqual(duration, 1)

    def test_actual_renewal_date_calculation(self):
        item = {
            "expiry_date": date(2027, 1, 1),
            "renewal_duration_years": 1,
            "issue_date": date(2026, 1, 1),
        }
        new_expiry, duration = calculate_new_expiry(
            item,
            "renewal_date",
            renewal_date=date(2026, 7, 15),
        )
        self.assertEqual(new_expiry, datetime(2027, 7, 15))
        self.assertEqual(duration, 1)

    def test_manual_expiry_date_calculation(self):
        item = {
            "expiry_date": date(2027, 1, 1),
            "renewal_duration_years": 1,
            "issue_date": date(2026, 1, 1),
        }
        new_expiry, duration = calculate_new_expiry(
            item,
            "manual",
            manual_expiry_date=date(2029, 3, 31),
        )
        self.assertEqual(new_expiry, datetime(2029, 3, 31))
        self.assertEqual(duration, 1)

    def test_renewal_calculations_preserve_the_selected_wall_clock_time(self):
        item = {
            "expiry_date": datetime(2027, 1, 31, 10, 22, 35),
            "renewal_duration_years": 1,
            "issue_date": datetime(2026, 1, 31, 10, 22, 35),
        }
        extended, _ = calculate_new_expiry(item, "extend_existing_expiry")
        renewed, _ = calculate_new_expiry(
            item,
            "renewal_date",
            renewal_date=datetime(2026, 2, 28, 14, 5, 6),
        )

        self.assertEqual(extended, datetime(2028, 1, 31, 10, 22, 35))
        self.assertEqual(renewed, datetime(2027, 2, 28, 14, 5, 6))

    def test_renewal_date_only_input_remains_compatible_at_midnight(self):
        item = {
            "expiry_date": date(2027, 1, 1),
            "renewal_duration_years": 1,
            "issue_date": date(2026, 1, 1),
        }
        new_expiry, _ = calculate_new_expiry(
            item,
            "renewal_date",
            renewal_date="2026-07-15",
        )
        self.assertEqual(new_expiry, datetime(2027, 7, 15))

    def test_slack_delivery_requires_bot_token(self):
        with patch.dict(os.environ, {
            "SLACK_ENABLED": "true",
            "SLACK_BOT_TOKEN": "",
        }):
            result = send_slack_message(
                {
                    "status": "active",
                    "slack_enabled": True,
                    "slack_channel": "C123",
                },
                "Test message",
            )
            self.assertFalse(result["success"])
            self.assertEqual(result["error"]["code"], "configuration_error")


if __name__ == "__main__":
    unittest.main()
