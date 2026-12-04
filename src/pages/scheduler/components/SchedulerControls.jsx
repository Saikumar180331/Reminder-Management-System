import { Play, Power, Send } from "lucide-react";
import SchedulerStatus from "./SchedulerStatus";

function SchedulerControls({
  settings,
  busy,
  onToggle,
  onRunNow,
  onRunSlackReminders
}) {
  return (
    <section className="scheduler-panel scheduler-controls">
      <div>
        <span className="scheduler-eyebrow">Continuous automatic scheduler</span>
        <h2>Automatic and manual controls</h2>
        <p>
          The backend checks enabled reminder rules every 30 seconds. Eligible Slack reminders are sent automatically when delivery is enabled and no pause or recipient gate applies.
        </p>
      </div>
      <div className="scheduler-control-actions">
        <SchedulerStatus active={settings.active} />
        <button
          className="scheduler-button scheduler-button-secondary"
          type="button"
          onClick={() => onToggle(!settings.active)}
        >
          <Power size={17} />
          {settings.active ? "Deactivate" : "Activate"}
        </button>
        <button
          className="scheduler-button scheduler-button-primary"
          disabled={busy}
          type="button"
          onClick={onRunNow}
        >
          <Play size={17} />
          {busy ? "Simulating..." : "Run Now"}
        </button>
        {onRunSlackReminders && (
          <button
            className="scheduler-button scheduler-button-danger"
            disabled={busy}
            type="button"
            onClick={onRunSlackReminders}
          >
            <Send size={17} />
            {busy ? "Processing..." : "Run Now – Send Slack Reminders"}
          </button>
        )}
      </div>
      <p className="scheduler-simulation-note">
        Run Now performs Safe Processing only. Manual Slack delivery is separate and requires confirmation; it does not control automatic scheduling.
      </p>
    </section>
  );
}

export default SchedulerControls;
