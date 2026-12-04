import { useState } from "react";

function GeneralSettings({ value, onSave, isSaving }) {
  const [form, setForm] = useState({ ...value, dateFormat: "MM/DD/YYYY" });

  const update = event => {
    const { name, value: inputValue } = event.target;
    setForm(previous => ({ ...previous, [name]: inputValue }));
  };

  const submit = event => {
    event.preventDefault();
    onSave(form);
  };

  return (
    <form className="settings-form" onSubmit={submit}>
      <div className="settings-field">
        <label htmlFor="organizationName">Organization name</label>
        <input
          id="organizationName"
          maxLength={100}
          name="organizationName"
          value={form.organizationName}
          onChange={update}
          required
        />
        <small>Used as the display name for this application.</small>
      </div>

      <div className="settings-form-grid">
        <div className="settings-field">
          <label htmlFor="settingsTimezone">Timezone</label>
          <select id="settingsTimezone" name="timezone" value={form.timezone} onChange={update}>
            <option value="UTC">UTC</option>
            <option value="America/New_York">Eastern Time</option>
            <option value="America/Chicago">Central Time</option>
            <option value="America/Los_Angeles">Pacific Time</option>
            <option value="Europe/London">London</option>
            <option value="Asia/Kolkata">India Standard Time</option>
            <option value="Asia/Tokyo">Japan Standard Time</option>
          </select>
        </div>

        <div className="settings-field">
          <label htmlFor="settingsDateFormat">Date format</label>
          <select id="settingsDateFormat" name="dateFormat" value={form.dateFormat} disabled>
            <option value="MM/DD/YYYY">MM/DD/YYYY</option>
          </select>
        </div>

        <div className="settings-field">
          <label htmlFor="settingsLanguage">Language</label>
          <select id="settingsLanguage" name="language" value={form.language} onChange={update}>
            <option value="English">English</option>
          </select>
        </div>

        <div className="settings-field">
          <label htmlFor="weekStartsOn">Week starts on</label>
          <select id="weekStartsOn" name="weekStartsOn" value={form.weekStartsOn} onChange={update}>
            <option value="Sunday">Sunday</option>
            <option value="Monday">Monday</option>
          </select>
        </div>
      </div>

      <div className="settings-actions">
        <button className="settings-save-button" disabled={isSaving} type="submit">
          {isSaving ? "Saving..." : "Save general settings"}
        </button>
      </div>
    </form>
  );
}

export default GeneralSettings;