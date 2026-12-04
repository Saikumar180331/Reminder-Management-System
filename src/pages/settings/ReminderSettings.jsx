import { useState } from "react";

const DEFAULT_DAY_OPTIONS = [30, 14, 7, 3, 1];

function ReminderSettings({ value, onSave, isSaving }) {
  const [form, setForm] = useState(value);

  const toggleDay = day => {
    setForm(previous => {
      const currentDays = previous.daysBefore || [];
      const daysBefore = currentDays.includes(day)
        ? currentDays.filter(value => value !== day)
        : [...currentDays, day].sort((first, second) => second - first);
      return { ...previous, daysBefore };
    });
  };

  const toggleRule = ruleCode => {
    setForm(previous => {
      const rules = previous.rules.map(rule => (
        rule.ruleCode === ruleCode
          ? { ...rule, enabled: !rule.enabled }
          : rule
      ));
      return { ...previous, rules };
    });
  };

  const dayOptions = [...new Set([
    ...DEFAULT_DAY_OPTIONS,
    ...(form.daysBefore || [])
  ])].sort((first, second) => second - first);

  return (
    <form
      className="settings-form"
      onSubmit={event => {
        event.preventDefault();
        onSave(form);
      }}
    >
      <label className="settings-toggle-row" htmlFor="remindersEnabled">
        <span className="settings-toggle-copy">
          <strong>Enable item expiry reminders</strong>
          <small>Use the selected lead times for items with expiry dates.</small>
        </span>
        <input
          checked={Boolean(form.enabled)}
          id="remindersEnabled"
          onChange={event => setForm(previous => ({ ...previous, enabled: event.target.checked }))}
          type="checkbox"
        />
      </label>

      <fieldset className="reminder-intervals" disabled={!form.enabled}>
        <legend>Default reminder days</legend>
        <div className="reminder-interval-options">
          {dayOptions.map(day => (
            <label
              className="reminder-interval-option"
              htmlFor={`reminder-day-${day}`}
              key={day}
            >
              <input
                checked={(form.daysBefore || []).includes(day)}
                id={`reminder-day-${day}`}
                onChange={() => toggleDay(day)}
                type="checkbox"
              />
              {day === 0 ? "On expiry date" : `${day} days before`}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="reminder-intervals" disabled={!form.enabled}>
        <legend>Reminder rules</legend>
        <div className="reminder-interval-options">
          {form.rules.map(rule => (
            <label
              className="reminder-interval-option"
              htmlFor={`reminder-rule-${rule.ruleCode}`}
              key={rule.ruleCode}
            >
              <input
                checked={Boolean(rule.enabled)}
                id={`reminder-rule-${rule.ruleCode}`}
                onChange={() => toggleRule(rule.ruleCode)}
                type="checkbox"
              />
              <span>
                <strong>{rule.name}</strong>
                <small>
                  {rule.interval_value === 0
                    ? "Expiry date"
                    : `${rule.interval_value} ${rule.interval_unit} before`}
                </small>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <label className="settings-toggle-row" htmlFor="includeExpired">
        <span className="settings-toggle-copy">
          <strong>Include already-expired items</strong>
          <small>Keep expired items visible in reminder-related views.</small>
        </span>
        <input
          checked={Boolean(form.includeExpired)}
          id="includeExpired"
          onChange={event => setForm(previous => ({ ...previous, includeExpired: event.target.checked }))}
          type="checkbox"
        />
      </label>

      <div className="settings-actions">
        <button className="settings-save-button" disabled={isSaving} type="submit">
          {isSaving ? "Saving..." : "Save reminder settings"}
        </button>
      </div>
    </form>
  );
}

export default ReminderSettings;