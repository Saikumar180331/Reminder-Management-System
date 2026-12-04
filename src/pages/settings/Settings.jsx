import { useEffect, useState } from "react";
import {
  Bell,
  CalendarDays,
  Clock,
  Palette,
  Settings as SettingsIcon,
  UserRound
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import AccountSettings from "./AccountSettings";
import AppearanceSettings from "./AppearanceSettings";
import GeneralSettings from "./GeneralSettings";
import NotificationSettings from "./NotificationSettings";
import ReminderSettings from "./ReminderSettings";
import SchedulerSettings from "./SchedulerSettings";
import {
  getSettingsSnapshot,
  saveAdminPreferences,
  saveGeneralSettings,
  saveNotificationSettings,
  saveReminderSettings,
  saveSchedulerSettings,
  writeSettingsCompatibilityCache
} from "../../services/settingsApiService";
import "../../styles/settings/settings.css";
import "../../styles/settings/general-settings.css";
import "../../styles/settings/notification-settings.css";
import "../../styles/settings/reminder-settings.css";
import "../../styles/settings/account-settings.css";
import "../../styles/settings/appearance-settings.css";
import "../../styles/settings/scheduler-settings.css";

const SECTIONS = [
  { id: "general", label: "General", icon: SettingsIcon, component: GeneralSettings },
  { id: "notifications", label: "Notifications", icon: Bell, component: NotificationSettings },
  { id: "reminders", label: "Reminders", icon: Clock, component: ReminderSettings },
  { id: "account", label: "Account", icon: UserRound, component: AccountSettings },
  { id: "appearance", label: "Appearance", icon: Palette, component: AppearanceSettings },
  { id: "scheduler", label: "Scheduler", icon: CalendarDays, component: SchedulerSettings }
];

function Settings() {
  const { user } = useAuth();
  const [savedState, setSavedState] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [activeSection, setActiveSection] = useState("general");
  const [notice, setNotice] = useState("");
  const [saveError, setSaveError] = useState("");
  const [cacheWarning, setCacheWarning] = useState("");
  const [savingSection, setSavingSection] = useState("");

  useEffect(() => {
    let active = true;

    async function loadFromServer() {
      setIsLoading(true);
      setLoadError("");
      try {
        const settings = await getSettingsSnapshot();
        if (!active) {
          return;
        }
        setSavedState(settings);
        try {
          writeSettingsCompatibilityCache(settings);
          setCacheWarning("");
        } catch (error) {
          console.error("Settings loaded, but compatibility cache could not update:", error);
          setCacheWarning("Settings loaded, but other existing views may not refresh until reloaded.");
        }
      } catch (error) {
        if (active) {
          setLoadError(error instanceof Error ? error.message : "Unable to load Settings.");
        }
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    }

    loadFromServer();
    return () => {
      active = false;
    };
  }, [reloadKey]);

  const currentSection = SECTIONS.find(section => section.id === activeSection);
  const SectionComponent = currentSection.component;
  const appearance = savedState?.appearance;
  const theme = appearance?.theme || "system";

  const handleSave = async (section, updates) => {
    setSavingSection(section);
    setNotice("");
    setSaveError("");
    try {
      let updatedSettings;
      if (section === "general") {
        updatedSettings = {
          ...savedState,
          general: await saveGeneralSettings(updates)
        };
      } else if (section === "notifications") {
        updatedSettings = {
          ...savedState,
          notifications: await saveNotificationSettings(updates)
        };
      } else if (section === "reminders") {
        updatedSettings = {
          ...savedState,
          reminders: await saveReminderSettings(updates)
        };
      } else if (section === "account" || section === "appearance") {
        updatedSettings = {
          ...savedState,
          ...await saveAdminPreferences(updates)
        };
      } else {
        updatedSettings = {
          ...savedState,
          scheduler: await saveSchedulerSettings(updates)
        };
      }

      setSavedState(updatedSettings);
      try {
        writeSettingsCompatibilityCache(updatedSettings);
        setCacheWarning("");
      } catch (error) {
        console.error("Settings were saved, but compatibility cache could not update:", error);
        setCacheWarning("Settings were saved, but other existing views may need a reload.");
      }
      setNotice(`${currentSection.label} settings saved.`);
    } catch (error) {
      setSaveError(error instanceof Error ? error.message : "Unable to save Settings.");
    } finally {
      setSavingSection("");
    }
  };

  return (
    <main
      className="settings-module"
      data-compact={appearance?.compactMode ? "true" : "false"}
      data-theme={theme}
    >
      <header className="settings-header">
        <div>
          <h1>Settings</h1>
          <p>Manage your application preferences.</p>
        </div>
      </header>

      <div className="settings-storage-note">
        Settings are loaded from MySQL and saved to the application or administrator preferences.
        Saving a template does not send notifications.
      </div>
      {loadError && (
        <div className="settings-message settings-message-error" role="alert">
          {loadError}
          <button type="button" onClick={() => setReloadKey(value => value + 1)}>
            Retry
          </button>
        </div>
      )}
      {cacheWarning && (
        <div className="settings-message settings-message-error" role="alert">
          {cacheWarning}
        </div>
      )}
      {notice && (
        <div className="settings-message settings-message-success" role="status">
          {notice}
        </div>
      )}
      {saveError && (
        <div className="settings-message settings-message-error" role="alert">
          {saveError}
        </div>
      )}

      <div className="settings-layout">
        <nav className="settings-nav" aria-label="Settings sections">
          {SECTIONS.map(section => {
            const Icon = section.icon;

            return (
              <button
                aria-current={activeSection === section.id ? "page" : undefined}
                className={`settings-nav-item ${activeSection === section.id ? "active" : ""}`}
                disabled={Boolean(savingSection) || isLoading}
                key={section.id}
                type="button"
                onClick={() => {
                  setActiveSection(section.id);
                  setNotice("");
                }}
              >
                <Icon size={18} />
                <span>{section.label}</span>
              </button>
            );
          })}
        </nav>

        <section className="settings-panel" aria-labelledby="settings-panel-title">
          <div className="settings-panel-heading">
            <h2 id="settings-panel-title">{currentSection.label} settings</h2>
            <p>Update your {currentSection.label.toLowerCase()} preferences below.</p>
          </div>
          {isLoading ? (
            <p role="status">Loading Settings...</p>
          ) : savedState ? (
            <SectionComponent
              companyName={savedState.general.organizationName}
              isSaving={savingSection === activeSection}
              timeZone={savedState.general.timezone}
              user={user}
              value={savedState[activeSection]}
              onSave={updates => handleSave(activeSection, updates)}
            />
          ) : null}
        </section>
      </div>
    </main>
  );
}

export default Settings;