import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  getDateKeyInTimeZone,
  getSchedulerState,
  getUpcomingReminders,
  runScheduler,
  runSlackReminders,
  saveSchedulerConfiguration,
  SCHEDULER_UPDATED_EVENT,
  setNotificationsPaused
} from "../../services/schedulerService";
import { getReminderLogs } from "../../services/reminderLogService";
import GlobalNotificationControls from "./components/GlobalNotificationControls";
import NextExecution from "./components/NextExecution";
import SchedulerControls from "./components/SchedulerControls";
import SchedulerSummaryCards from "./components/SchedulerSummaryCards";
import UpcomingRemindersTable from "./components/UpcomingRemindersTable";
import ConfirmationModal from "./components/ConfirmationModal";

function SchedulerDashboard() {
  const [dashboard, setDashboard] = useState({
    state: null,
    upcoming: [],
    dueToday: 0,
    failedJobs: 0,
    error: ""
  });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [confirmSlackOpen, setConfirmSlackOpen] = useState(false);
  const [slackExecution, setSlackExecution] = useState(null);

  const refresh = useCallback(async () => {
    try {
      const state = await getSchedulerState();
      const today = getDateKeyInTimeZone(new Date(), state.settings.timezone);
      const [upcomingResult, dueResult, failuresResult] = await Promise.all([
        getUpcomingReminders({ page: 1, pageSize: 5 }),
        getUpcomingReminders({
          page: 1,
          pageSize: 1,
          startDate: today,
          endDate: today
        }),
        getReminderLogs({ status: "failed", page: 1, page_size: 1 })
      ]);
      setDashboard({
        state,
        upcoming: upcomingResult.records,
        dueToday: dueResult.total,
        failedJobs: failuresResult.total,
        error: ""
      });
    } catch (requestError) {
      setDashboard(current => ({
        ...current,
        error: requestError.message || "Unable to load Scheduler data."
      }));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    window.addEventListener(SCHEDULER_UPDATED_EVENT, refresh);
    return () => window.removeEventListener(SCHEDULER_UPDATED_EVENT, refresh);
  }, [refresh]);

  const state = dashboard.state;
  const summary = useMemo(() => {
    const latest = state?.executionHistory?.[0];
    return {
      active: Boolean(state?.settings?.active),
      totalItemsChecked: latest?.totalItemsChecked || 0,
      remindersDue: dashboard.dueToday,
      notificationsTriggered: latest?.notificationsProcessed || 0,
      failedJobs: dashboard.failedJobs,
      pollingInterval: `${state?.settings?.pollIntervalSeconds || 30} seconds`
    };
  }, [state, dashboard.dueToday, dashboard.failedJobs]);

  const handleRunNow = async () => {
    setBusy(true);
    setFeedback("");
    try {
      const result = await runScheduler();
      setFeedback(result.message);
      await refresh();
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to run safe scheduler processing.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunSlackReminders = async () => {
    setConfirmSlackOpen(false);
    setBusy(true);
    setFeedback("");
    setSlackExecution(null);
    try {
      const result = await runSlackReminders();
      setSlackExecution(result.execution);
      setFeedback(result.message);
      await refresh();
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to send Slack reminders.");
    } finally {
      setBusy(false);
    }
  };

  const handleSchedulerToggle = async active => {
    try {
      await saveSchedulerConfiguration({ active });
      setFeedback(`Scheduler is now ${active ? "Active" : "Inactive"}. Manual safe runs remain available.`);
      await refresh();
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to update scheduler status.");
    }
  };

  const handleNotificationPause = async paused => {
    try {
      await setNotificationsPaused(paused);
      setFeedback(paused
        ? "Stop All Messages is enabled. Scheduler processing and Slack delivery are paused."
        : "Processing resumed. Safe Processing remains no-delivery; a separate confirmed Slack run may send messages when enabled.");
      await refresh();
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to update Stop All Messages.");
    }
  };

  if (loading) {
    return <section className="scheduler-page" role="status">Loading Scheduler data...</section>;
  }
  if (!state) {
    return (
      <section className="scheduler-page">
        <div className="scheduler-alert" role="alert">{dashboard.error}</div>
      </section>
    );
  }

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div>
          <h2>Scheduler Dashboard</h2>
          <p>Automatic Slack reminders are checked continuously by the backend. Safe Processing and manual Slack delivery remain separate actions.</p>
        </div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/settings">
          Configure Schedule
        </Link>
      </div>
      {dashboard.error && <div className="scheduler-alert" role="alert">{dashboard.error}</div>}
      {feedback && <div className="scheduler-feedback" role="status">{feedback}</div>}
      {slackExecution && (
        <section className="scheduler-panel scheduler-delivery-results" aria-live="polite">
          <h2>Slack delivery results</h2>
          <div className="scheduler-delivery-counts">
            <span>Eligible reminders: <strong>{slackExecution.eligibleReminders}</strong></span>
            <span>Sent: <strong>{slackExecution.successfulNotifications}</strong></span>
            <span>Failed: <strong>{slackExecution.failedNotifications}</strong></span>
            <span>Skipped: <strong>{slackExecution.skippedReminders.length}</strong></span>
          </div>
          {slackExecution.skippedReminders.length > 0 && (
            <ul className="scheduler-skipped-list">
              {slackExecution.skippedReminders.map((reminder, index) => (
                <li key={`${reminder.itemId}-${reminder.ruleName}-${index}`}>
                  <strong>{reminder.itemName}</strong>
                  {reminder.employeeName ? ` — ${reminder.employeeName}` : ""}
                  {`: ${reminder.reason}`}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      <SchedulerSummaryCards summary={summary} />
      <SchedulerControls
        busy={busy}
        onRunNow={handleRunNow}
        onRunSlackReminders={() => setConfirmSlackOpen(true)}
        onToggle={handleSchedulerToggle}
        settings={state.settings}
      />
      <ConfirmationModal
        open={confirmSlackOpen}
        title="Send Slack reminders now?"
        message="This action will send real Slack messages to eligible recipients. Safe Processing does not send messages. Email and SMS will not be sent."
        confirmLabel="Send Slack reminders"
        danger
        confirmDisabled={busy}
        onConfirm={handleRunSlackReminders}
        onCancel={() => setConfirmSlackOpen(false)}
      />
      <GlobalNotificationControls
        paused={state.notificationsPaused}
        onChange={handleNotificationPause}
      />
      <NextExecution settings={state.settings} />

      <div className="scheduler-section-heading">
        <div>
          <h2>Upcoming Reminders</h2>
          <p>Calculated from live Items, active Recipients, and enabled reminder rules.</p>
        </div>
        <Link to="/scheduler/upcoming-reminders">View all</Link>
      </div>
      <div className="scheduler-panel">
        <UpcomingRemindersTable reminders={dashboard.upcoming} />
      </div>

    </section>
  );
}

export default SchedulerDashboard;
