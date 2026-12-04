import { lazy, Suspense, useState } from "react";

const NotificationTemplates = lazy(() => import("./components/NotificationTemplates"));

const OPTIONS = [
  {
    key: "emailEnabled",
    title: "Email notifications",
    description: "Receive reminder notices by email when email delivery is connected."
  },
  {
    key: "inAppEnabled",
    title: "In-app notifications",
    description: "Show notification updates inside the application."
  },
  {
    key: "browserEnabled",
    title: "Browser notifications",
    description: "Allow this browser to show desktop notifications when supported."
  },
  {
    key: "dailyDigest",
    title: "Daily summary",
    description: "Receive one summary of upcoming deadlines each day."
  }
];

function NotificationSettings({ value, onSave, companyName, isSaving, timeZone }) {
  const [form, setForm] = useState(value);

  const toggle = key => {
    setForm(previous => ({ ...previous, [key]: !previous[key] }));
  };

  return (
    <>
      <form
        className="settings-form"
        onSubmit={event => {
          event.preventDefault();
          onSave(form);
        }}
      >
        <div className="settings-toggle-list">
          {OPTIONS.map(option => (
            <label className="settings-toggle-row" htmlFor={option.key} key={option.key}>
              <span className="settings-toggle-copy">
                <strong>{option.title}</strong>
                <small>{option.description}</small>
              </span>
              <input
                checked={Boolean(form[option.key])}
                id={option.key}
                onChange={() => toggle(option.key)}
                type="checkbox"
              />
            </label>
          ))}
        </div>
        <div className="settings-actions">
          <button className="settings-save-button" disabled={isSaving} type="submit">
            {isSaving ? "Saving..." : "Save notification settings"}
          </button>
        </div>
      </form>
      <Suspense fallback={<p className="settings-storage-note">Loading notification templates...</p>}>
        <NotificationTemplates companyName={companyName} timeZone={timeZone} />
      </Suspense>
    </>
  );
}

export default NotificationSettings;