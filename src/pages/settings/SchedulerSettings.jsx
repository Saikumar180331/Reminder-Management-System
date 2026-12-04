import { useState } from "react";
import { formatDisplayDateTime } from "../../utils/dateUtils";

function formatExecutionTime(value, timeZone) {
  if (!value) {
    return "Not available";
  }
  return formatDisplayDateTime(value, "Not available", timeZone);
}

function SchedulerSettings({ value, timeZone, onSave, isSaving }) {
  const [form, setForm] = useState(value);
  const update = event => {
    const { name, value: inputValue, checked, type } = event.target;
    setForm(previous => ({
      ...previous,
      [name]: type === "checkbox" ? checked : inputValue
    }));
  };

  return (
    <form
      className="settings-form"
      onSubmit={event => {
        event.preventDefault();
        onSave(form);
      }}
    >
      <label className="settings-toggle-row" htmlFor="schedulerEnabled">
        <span className="settings-toggle-copy">
          <strong>Enable scheduler</strong>
          <small>Allow the backend worker to check due Slack reminders continuously.</small>
        </span>
        <input
          checked={Boolean(form.enabled)}
          id="schedulerEnabled"
          name="enabled"
          onChange={update}
          type="checkbox"
        />
      </label>

      <div className="scheduler-execution-times" aria-live="polite">
        <div>
          <span>Execution mode</span>
          <strong>Continuous automatic polling</strong>
        </div>
        <div>
          <span>Polling interval</span>
          <strong>Every 30 seconds</strong>
        </div>
        <div>
          <span>Timezone</span>
          <strong>{timeZone || "America/New_York"}</strong>
        </div>
        <div>
          <span>Last scheduler run</span>
          <strong>{formatExecutionTime(form.lastExecutionAt, timeZone)}</strong>
        </div>
      </div>

      <label className="settings-toggle-row" htmlFor="stopAllMessages">
        <span className="settings-toggle-copy">
          <strong>Stop all messages</strong>
          <small>Pause notification processing without changing individual channel settings.</small>
        </span>
        <input
          checked={Boolean(form.stopAllMessages)}
          id="stopAllMessages"
          name="stopAllMessages"
          onChange={update}
          type="checkbox"
        />
      </label>

      <div className="settings-actions">
        <button className="settings-save-button" disabled={isSaving} type="submit">
          {isSaving ? "Saving..." : "Save scheduler settings"}
        </button>
      </div>
    </form>
  );
}

export default SchedulerSettings;