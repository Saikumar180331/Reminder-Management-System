import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  formatSchedulerDateTime,
  getSchedulerState,
  runScheduler,
  saveSchedulerConfiguration,
  setNotificationsPaused
} from "../../services/schedulerService";
import GlobalNotificationControls from "./components/GlobalNotificationControls";
import SchedulerControls from "./components/SchedulerControls";

function SchedulerSettings() {
  const navigate = useNavigate();
  const [schedulerState, setSchedulerState] = useState(null);
  const [active, setActive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    getSchedulerState()
      .then(state => {
        setSchedulerState(state);
        setActive(state.settings.active);
      })
      .catch(requestError => {
        setError(requestError.message || "Unable to load Scheduler settings.");
      });
  }, []);

  const applyState = state => {
    setSchedulerState(state);
    setActive(state.settings.active);
  };

  const handleSave = async event => {
    event.preventDefault();
    setSaving(true);
    setError("");
    setFeedback("");
    try {
      const state = await saveSchedulerConfiguration({ active });
      applyState(state);
      setFeedback("Continuous scheduler settings saved.");
    } catch (requestError) {
      setError(requestError.message || "Unable to save Scheduler settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleToggle = async nextActive => {
    setActive(nextActive);
    setError("");
    try {
      const state = await saveSchedulerConfiguration({ active: nextActive });
      applyState(state);
      setFeedback(`Scheduler is now ${nextActive ? "Active" : "Inactive"}.`);
    } catch (requestError) {
      setActive(!nextActive);
      setError(requestError.message || "Unable to update Scheduler status.");
    }
  };

  const handlePauseChange = async paused => {
    setError("");
    try {
      const state = await setNotificationsPaused(paused);
      applyState(state);
      setFeedback(paused
        ? "Stop All Messages is enabled. Scheduler processing and Slack delivery are paused."
        : "Processing resumed. Safe Processing remains no-delivery; Slack delivery requires a separate confirmed run.");
    } catch (requestError) {
      setError(requestError.message || "Unable to update Stop All Messages.");
    }
  };

  const handleRunNow = async () => {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      const result = await runScheduler();
      setFeedback(result.message);
      applyState(await getSchedulerState());
    } catch (requestError) {
      setError(requestError.message || "Unable to run safe scheduler processing.");
    } finally {
      setBusy(false);
    }
  };

  if (!schedulerState && !error) {
    return <section className="scheduler-page" role="status">Loading Scheduler settings...</section>;
  }
  if (!schedulerState) {
    return (
      <section className="scheduler-page">
        <div className="scheduler-alert" role="alert">{error}</div>
      </section>
    );
  }

  const settings = schedulerState.settings;
  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div>
          <h2>Scheduler Settings</h2>
          <p>The backend checks due reminders continuously, even when administrators are logged out or the frontend is closed.</p>
        </div>
      </div>
      {error && <div className="scheduler-alert" role="alert">{error}</div>}
      {feedback && <div className="scheduler-feedback" role="status">{feedback}</div>}

      <SchedulerControls
        busy={busy}
        onRunNow={handleRunNow}
        onToggle={handleToggle}
        settings={{ ...settings, active }}
      />

      <form className="scheduler-panel scheduler-settings-form" onSubmit={handleSave}>
        <div className="scheduler-section-heading">
          <div>
            <h2>Continuous Automatic Execution</h2>
            <p>Enabled reminder rules are checked every 30 seconds; the legacy daily execution time does not control delivery.</p>
          </div>
        </div>
        <div className="scheduler-form-grid">
          <label className="scheduler-field">
            <span>Scheduler Status</span>
            <select
              value={active ? "active" : "inactive"}
              onChange={event => setActive(event.target.value === "active")}
            >
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
          </label>
          <label className="scheduler-field">
            <span>Execution Mode</span>
            <input disabled readOnly value="Continuous" />
          </label>
          <label className="scheduler-field">
            <span>Polling Interval</span>
            <input disabled readOnly value={`${settings.pollIntervalSeconds} seconds`} />
          </label>
          <label className="scheduler-field">
            <span>Timezone</span>
            <input disabled readOnly value={settings.timezone} />
          </label>
          <label className="scheduler-field">
            <span>Last Execution</span>
            <input
              disabled
              readOnly
              value={settings.lastExecution
                ? formatSchedulerDateTime(settings.lastExecution, settings.timezone)
                : "No due reminder processed"}
            />
          </label>
          <label className="scheduler-field">
            <span>Background Worker Startup</span>
            <input disabled readOnly value={settings.backgroundSchedulerEnabled ? "Enabled" : "Disabled"} />
          </label>
          <label className="scheduler-field">
            <span>Slack Delivery</span>
            <input disabled readOnly value={settings.slackDeliveryEnabled ? "Enabled" : "Disabled"} />
          </label>
        </div>
        <div className="scheduler-form-actions">
          <button
            className="scheduler-button scheduler-button-primary"
            disabled={saving}
            type="submit"
          >
            {saving ? "Saving..." : "Save Settings"}
          </button>
        </div>
      </form>

      <GlobalNotificationControls
        paused={schedulerState.notificationsPaused}
        onChange={handlePauseChange}
      />
      <section className="scheduler-panel scheduler-info-panel">
        <h2>Safe Processing Mode</h2>
        <ul>
          <li>Automatic Slack reminders run continuously when the backend worker and Slack delivery are enabled.</li>
          <li>Manual Run Now performs Safe Processing only; use the separately confirmed Slack action for manual delivery.</li>
          <li>Stop All Messages pauses creation of reminder processing records.</li>
          <li>Automatic checks use the configured timezone and do not depend on this page or an administrator session.</li>
        </ul>
      </section>
      <button className="scheduler-text-button" type="button" onClick={() => navigate("/scheduler")}>
        Back to dashboard
      </button>
    </section>
  );
}

export default SchedulerSettings;
