import unittest
from datetime import date, datetime

from models.date_time_utils import (
    format_display_datetime,
    parse_local_datetime,
)


class DateTimeUtilityTests(unittest.TestCase):
    def test_parses_date_only_inputs_as_local_midnight(self):
        self.assertEqual(
            parse_local_datetime("2026-12-03", "expiry_date"),
            datetime(2026, 12, 3),
        )

    def test_parses_local_datetime_without_timezone_conversion(self):
        value = parse_local_datetime(
            "2026-12-03T10:22:35",
            "expiry_date",
        )
        self.assertEqual(value, datetime(2026, 12, 3, 10, 22, 35))
        self.assertEqual(
            format_display_datetime(value),
            "12/03/2026 10:22:35",
        )

    def test_preserves_date_objects_and_handles_null_display_values(self):
        self.assertEqual(format_display_datetime(date(2027, 1, 2)), "01/02/2027")
        self.assertEqual(format_display_datetime(None), "")

    def test_rejects_invalid_and_timezone_aware_inputs(self):
        for value in ("2026-02-30", "2026-12-03T10:22:00Z"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_local_datetime(value, "expiry_date")


if __name__ == "__main__":
    unittest.main()
