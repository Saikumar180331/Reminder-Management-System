import assert from "node:assert/strict";
import test from "node:test";
import {
  classifyExpiringItems,
  formatTimelineDate
} from "./expiryTimelineUtils.js";

test("classifies future item expiry times without including past times", () => {
  const result = classifyExpiringItems([
    { id: 1, expiry_date: "2026-03-15T10:30:00" },
    { id: 2, expiry_date: "2026-03-16" },
    { id: 3, expiry_date: "2026-03-29T10:00:00" },
    { id: 4, expiry_date: "2026-03-15T09:59:59" },
    { id: 5, expiry_date: "2026-02-30T12:00:00" }
  ], {
    now: new Date("2026-03-15T10:00:00Z"),
    timeZone: "UTC"
  });

  assert.deepEqual(result.categories.find(category => category.id === "today").items
    .map(item => item.id), [1]);
  assert.deepEqual(result.categories.find(category => category.id === "tomorrow").items
    .map(item => item.id), [2]);
  assert.deepEqual(result.categories.find(category => category.id === "fourteen-days").items
    .map(item => item.id), [3]);
  assert.equal(result.categorizedItems.length, 3);
  assert.equal(result.invalidExpiryDateCount, 1);
  assert.equal(
    result.categories.find(category => category.id === "today").items[0].remainingDays,
    1
  );
});

test("formats timeline date-times without shifting the stored wall-clock time", () => {
  assert.equal(
    formatTimelineDate("2026-12-03T10:22:00"),
    "12/03/2026 10:22:00"
  );
  assert.equal(formatTimelineDate("2026-03-15"), "03/15/2026");
  assert.equal(formatTimelineDate("invalid"), "Invalid date");
});
