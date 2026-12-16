import assert from "node:assert/strict";
import test from "node:test";
import {
  getActiveCompanyEmailSelection,
  getAvailableOrSavedCompanyEmailSelection,
  resetCompanyEmailSelection,
  updateCompanyEmailSelection
} from "./recipientEmailSelection.js";

test("company email selections support multiple choices and individual removal", () => {
  const first = updateCompanyEmailSelection(
    { companyId: "2", ids: [] },
    "2",
    "51",
    true
  );
  const multiple = updateCompanyEmailSelection(first, "2", "52", true);
  const removed = updateCompanyEmailSelection(multiple, "2", "51", false);

  assert.deepEqual(multiple, { companyId: "2", ids: ["51", "52"] });
  assert.deepEqual(removed, { companyId: "2", ids: ["52"] });
});

test("company changes clear old email selections", () => {
  assert.deepEqual(
    resetCompanyEmailSelection("9"),
    { companyId: "9", ids: [] }
  );
  assert.deepEqual(
    updateCompanyEmailSelection(
      { companyId: "2", ids: ["51", "52"] },
      "9",
      "91",
      true
    ),
    { companyId: "9", ids: ["91"] }
  );
});

test("only currently active addresses are retained for the selected company", () => {
  const selection = { companyId: "2", ids: ["51", "52", "53", "51"] };
  const available = [
    { id: "51", isActive: true },
    { id: "52", isActive: false },
    { id: "53", isActive: true }
  ];

  assert.deepEqual(
    getActiveCompanyEmailSelection(selection, "2", available),
    ["51", "53"]
  );
  assert.deepEqual(
    getActiveCompanyEmailSelection(selection, "9", available),
    []
  );
});

test("saved inactive addresses are retained but stale new selections are removed", () => {
  const selection = {
    companyId: "2",
    ids: ["51", "52", "53", "54"]
  };
  const available = [
    { id: "51", isActive: true },
    { id: "53", isActive: true }
  ];

  assert.deepEqual(
    getAvailableOrSavedCompanyEmailSelection(
      selection,
      "2",
      available,
      ["52"]
    ),
    ["51", "52", "53"]
  );
  const removedInactive = updateCompanyEmailSelection(
    selection,
    "2",
    "52",
    false
  );
  assert.deepEqual(
    getAvailableOrSavedCompanyEmailSelection(
      removedInactive,
      "2",
      available,
      ["52"]
    ),
    ["51", "53"]
  );
  assert.deepEqual(
    getAvailableOrSavedCompanyEmailSelection(
      { companyId: "2", ids: ["52"] },
      "2",
      available,
      []
    ),
    []
  );
  assert.deepEqual(
    getAvailableOrSavedCompanyEmailSelection(
      selection,
      "9",
      available,
      ["52"]
    ),
    []
  );
});
