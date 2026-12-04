import { useState } from "react";

function AccountSettings({ value, user, onSave, isSaving }) {
  const [displayName, setDisplayName] = useState(value.displayName || "");

  return (
    <form
      className="settings-form"
      onSubmit={event => {
        event.preventDefault();
        onSave({ displayName: displayName.trim() });
      }}
    >
      <div className="account-settings-profile">
        <div className="account-settings-avatar" aria-hidden="true">
          {(displayName || user?.email || "A").charAt(0).toUpperCase()}
        </div>
        <div>
          <strong>{displayName || "Administrator"}</strong>
          <span>{user?.email || "No account email available"}</span>
        </div>
      </div>

      <div className="settings-field">
        <label htmlFor="accountEmail">Account email</label>
        <input id="accountEmail" type="email" value={user?.email || ""} readOnly />
        <small>Email is managed by your administrator account.</small>
      </div>

      <div className="settings-field">
        <label htmlFor="accountDisplayName">Display name</label>
        <input
          autoComplete="name"
          id="accountDisplayName"
          maxLength={100}
          value={displayName}
          onChange={event => setDisplayName(event.target.value)}
          placeholder="Enter a display name"
        />
        <small>This display preference is stored with your administrator account.</small>
      </div>

      <div className="account-settings-security-note">
        Password changes are not available here because the current backend does not
        provide an account password-update endpoint.
      </div>

      <div className="settings-actions">
        <button className="settings-save-button" disabled={isSaving} type="submit">
          {isSaving ? "Saving..." : "Save display name"}
        </button>
      </div>
    </form>
  );
}

export default AccountSettings;