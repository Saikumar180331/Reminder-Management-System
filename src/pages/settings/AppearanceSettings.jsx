import { useState } from "react";

const THEMES = [
  { value: "light", title: "Light", description: "A bright appearance for the settings workspace." },
  { value: "dark", title: "Dark", description: "A darker appearance for the settings workspace." },
  { value: "system", title: "System", description: "Follow your device's light or dark preference." }
];

function AppearanceSettings({ value, onSave, isSaving }) {
  const [form, setForm] = useState(value);

  return (
    <form
      className="settings-form"
      onSubmit={event => {
        event.preventDefault();
        onSave(form);
      }}
    >
      <fieldset className="appearance-theme-options">
        <legend>Theme</legend>
        {THEMES.map(theme => (
          <label className="appearance-theme-option" htmlFor={`theme-${theme.value}`} key={theme.value}>
            <input
              checked={form.theme === theme.value}
              id={`theme-${theme.value}`}
              name="theme"
              onChange={() => setForm(previous => ({ ...previous, theme: theme.value }))}
              type="radio"
              value={theme.value}
            />
            <span>
              <strong>{theme.title}</strong>
              <small>{theme.description}</small>
            </span>
          </label>
        ))}
      </fieldset>

      <label className="settings-toggle-row" htmlFor="compactMode">
        <span className="settings-toggle-copy">
          <strong>Compact layout</strong>
          <small>Reduce spacing in the Settings page.</small>
        </span>
        <input
          checked={Boolean(form.compactMode)}
          id="compactMode"
          onChange={event => setForm(previous => ({ ...previous, compactMode: event.target.checked }))}
          type="checkbox"
        />
      </label>

      <div className="settings-actions">
        <button className="settings-save-button" disabled={isSaving} type="submit">
          {isSaving ? "Saving..." : "Save appearance"}
        </button>
      </div>
    </form>
  );
}

export default AppearanceSettings;