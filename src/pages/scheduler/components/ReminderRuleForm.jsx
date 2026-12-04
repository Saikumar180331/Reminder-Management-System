import { useState } from "react";

function ReminderRuleForm({ initialRule, onSubmit, onCancel, saving = false }) {
  const [name, setName] = useState(initialRule?.name || "");
  const [intervalUnit, setIntervalUnit] = useState(initialRule?.intervalUnit || "months");
  const [intervalValue, setIntervalValue] = useState(String(initialRule?.intervalValue ?? 1));
  const [enabled, setEnabled] = useState(initialRule?.enabled ?? true);
  const [error, setError] = useState("");

  const submit = event => {
    event.preventDefault();
    const numberValue = Number(intervalValue);

    if (!name.trim()) {
      setError("Enter a reminder rule name.");
      return;
    }
    if (!Number.isInteger(numberValue) || numberValue < 0 || (intervalUnit === "months" && numberValue === 0)) {
      setError("Enter a valid whole-number interval.");
      return;
    }

    setError("");
    onSubmit({ name: name.trim(), intervalUnit, intervalValue: numberValue, enabled });
  };

  return (
    <form className="scheduler-form" onSubmit={submit}>
      <div className="scheduler-form-grid">
        <label className="scheduler-field scheduler-field-wide">
          <span>Rule Name <b>*</b></span>
          <input maxLength="70" required value={name} onChange={event => setName(event.target.value)} />
        </label>
        <label className="scheduler-field">
          <span>Interval Type <b>*</b></span>
          <select value={intervalUnit} onChange={event => setIntervalUnit(event.target.value)}>
            <option value="months">Calendar months before expiry</option>
            <option value="days">Days before expiry</option>
          </select>
        </label>
        <label className="scheduler-field">
          <span>Interval <b>*</b></span>
          <input min="0" required type="number" value={intervalValue} onChange={event => setIntervalValue(event.target.value)} />
          <small>{intervalUnit === "months" ? "Uses calendar-month subtraction and clamps month-end dates." : "Use 0 for the expiry date itself."}</small>
        </label>
        <label className="scheduler-checkbox-field">
          <input checked={enabled} type="checkbox" onChange={event => setEnabled(event.target.checked)} />
          <span>Enable this reminder rule</span>
        </label>
      </div>
      {error && <p className="scheduler-inline-error" role="alert">{error}</p>}
      <div className="scheduler-form-actions">
        <button className="scheduler-button scheduler-button-secondary" disabled={saving} type="button" onClick={onCancel}>Cancel</button>
        <button className="scheduler-button scheduler-button-primary" disabled={saving} type="submit">{saving ? "Saving..." : "Save Rule"}</button>
      </div>
    </form>
  );
}

export default ReminderRuleForm;
