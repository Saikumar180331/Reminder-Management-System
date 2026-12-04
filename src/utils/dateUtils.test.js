import assert from "node:assert/strict";
import test from "node:test";
import {
  formatDatesInText,
  formatDisplayDate,
  formatDisplayDateTime,
  DISPLAY_TIME_ZONE,
  getDateTimeInputValue,
  isValidDateKey,
  normalizeDateInput,
  normalizeDateTimeInput,
  parseDateTimeLocal
} from "./dateUtils.js";

test("formats the required ISO date examples as MM/DD/YYYY", () => {
  assert.equal(formatDisplayDate("2026-12-03"), "12/03/2026");
  assert.equal(formatDisplayDate("2027-01-02"), "01/02/2027");
  assert.equal(formatDisplayDate("2026-11-09"), "11/09/2026");
  assert.equal(formatDisplayDate("2026-03-15"), "03/15/2026");
});

test("rejects null and invalid dates without throwing", () => {
  assert.equal(formatDisplayDate(null), "-");
  assert.equal(formatDisplayDate("2026-02-30", "Not available"), "Not available");
  assert.equal(formatDisplayDate(new Date(Number.NaN)), "-");
  assert.equal(isValidDateKey("2026-02-30"), false);
  assert.equal(isValidDateKey("2026-02-28"), true);
});

test("uses the literal calendar date from ISO date and datetime strings", () => {
  assert.equal(formatDisplayDate("2026-12-03T00:15:00+14:00"), "12/03/2026");
  assert.equal(formatDatesInText("Renewed 2026-03-15 to 2026-11-09."), "Renewed 03/15/2026 to 11/09/2026.");
});

test("formats Date instances using their local calendar date", () => {
  assert.equal(formatDisplayDate(new Date(2026, 0, 2)), "01/02/2026");
});

test("formats local date-times without timezone shifts", () => {
  assert.equal(
    formatDisplayDateTime("2026-12-03T10:22:00"),
    "12/03/2026 10:22:00"
  );
  assert.equal(formatDisplayDateTime("2026-12-03"), "12/03/2026");
  assert.equal(
    formatDisplayDateTime("2026-12-03T10:22:00+14:00"),
    "12/02/2026 15:22:00"
  );
  assert.equal(
    formatDisplayDateTime(
      "2026-12-03T10:22:00+14:00",
      "-",
      "America/Los_Angeles"
    ),
    "12/02/2026 15:22:00"
  );
  assert.equal(DISPLAY_TIME_ZONE, "America/New_York");
  assert.equal(
    formatDisplayDateTime("2026-01-15T15:22:33Z"),
    "01/15/2026 10:22:33"
  );
  assert.equal(
    formatDisplayDateTime("2026-07-15T14:22:33Z"),
    "07/15/2026 10:22:33"
  );
  assert.equal(
    formatDisplayDateTime("2026-01-15T15:22:33", "-", "UTC"),
    "01/15/2026 10:22:33"
  );
  assert.equal(
    formatDisplayDateTime("2026-07-15T14:22:33", "-", "UTC"),
    "07/15/2026 10:22:33"
  );
  assert.equal(
    formatDisplayDateTime("2026-01-15T10:22:33", "-", "America/Los_Angeles"),
    "01/15/2026 13:22:33"
  );
  assert.equal(
    formatDisplayDateTime("2026-07-15T10:22:33", "-", "America/Los_Angeles"),
    "07/15/2026 13:22:33"
  );
  assert.equal(
    formatDisplayDateTime("2026-03-08T06:30:00Z"),
    "03/08/2026 01:30:00"
  );
  assert.equal(
    formatDisplayDateTime("2026-03-08T07:30:00Z"),
    "03/08/2026 03:30:00"
  );
  assert.equal(
    formatDisplayDateTime("2026-07-15T10:22:33", "Unavailable", "Not/A_Timezone"),
    "Unavailable"
  );
  assert.equal(
    formatDatesInText("Delivery at 2026-01-15T15:22:33.", "UTC"),
    "Delivery at 01/15/2026 10:22:33."
  );
  assert.equal(
    formatDisplayDateTime(new Date("2026-07-15T14:22:33Z")),
    "07/15/2026 10:22:33"
  );
  assert.equal(formatDisplayDateTime(null), "-");
  assert.equal(formatDisplayDateTime("invalid", "Unavailable"), "Unavailable");
});

test("normalizes date-time input and preserves local wall-clock values", () => {
  assert.equal(
    normalizeDateTimeInput("2026-12-03"),
    "2026-12-03T00:00:00"
  );
  assert.equal(
    normalizeDateTimeInput("2026-12-03T10:22"),
    "2026-12-03T10:22:00"
  );
  assert.equal(
    normalizeDateTimeInput("12/03/2026 10:22:00"),
    "2026-12-03T10:22:00"
  );
  assert.equal(normalizeDateTimeInput("2026-12-03T10:22:00Z"), null);
  assert.equal(normalizeDateTimeInput("2026-02-30T10:22"), null);
  assert.equal(
    getDateTimeInputValue("2026-12-03T10:22:00"),
    "2026-12-03T10:22:00"
  );
  assert.equal(
    parseDateTimeLocal("2026-12-03T10:22:00").getHours(),
    10
  );
});

test("keeps CSV date imports compatible with ISO and US date values", () => {
  assert.equal(normalizeDateInput("2026-12-03"), "2026-12-03");
  assert.equal(normalizeDateInput("01/02/2027"), "2027-01-02");
  assert.equal(normalizeDateInput(" 11/09/2026 "), "2026-11-09");
  assert.equal(normalizeDateInput("02/30/2026"), null);
});
