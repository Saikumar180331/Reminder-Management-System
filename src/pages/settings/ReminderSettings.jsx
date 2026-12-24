import { useState } from "react";

function ReminderSettings({ value, onSave, isSaving }) {
  const [form, setForm] = useState(value);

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

      <p className="settings-help">
        Reminder rules are selected independently for each item when it is added or edited.
      </p>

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