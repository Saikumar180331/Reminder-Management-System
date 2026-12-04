import { BellOff, BellRing } from "lucide-react";
import { useState } from "react";
import ConfirmationModal from "./ConfirmationModal";

function GlobalNotificationControls({ paused, onChange }) {
  const [confirmPause, setConfirmPause] = useState(false);

  return (
    <>
      <section className="scheduler-panel scheduler-global-controls">
        <div className="scheduler-global-copy">
          <span className={`scheduler-global-icon ${paused ? "scheduler-global-paused" : ""}`}>
            {paused ? <BellOff size={20} /> : <BellRing size={20} />}
          </span>
          <div>
            <span className="scheduler-eyebrow">Global notification control</span>
            <h2>{paused ? "Processing Paused" : "Notifications Enabled"}</h2>
            <p>
              {paused
                ? "Stop All Messages blocks scheduler processing and Slack delivery."
                : "Safe Processing never sends messages. A separate confirmed run can send Slack when enabled; Email and SMS remain disabled."}
            </p>
          </div>
        </div>
        {paused ? (
          <button
            className="scheduler-button scheduler-button-primary"
            type="button"
            onClick={() => onChange(false)}
          >
            <BellRing size={17} />
            Resume Processing
          </button>
        ) : (
          <button
            className="scheduler-button scheduler-button-danger"
            type="button"
            onClick={() => setConfirmPause(true)}
          >
            <BellOff size={17} />
            Stop All Messages
          </button>
        )}
      </section>
      <ConfirmationModal
        cancelLabel="Keep Enabled"
        confirmLabel="Stop All Messages"
        danger
        message="This pauses scheduler processing and Slack reminder delivery. Email and SMS are not sent by this integration, and previously processed notifications will not be resent."
        onCancel={() => setConfirmPause(false)}
        onConfirm={() => {
          setConfirmPause(false);
          onChange(true);
        }}
        open={confirmPause}
        title="Pause all notifications?"
      />
    </>
  );
}

export default GlobalNotificationControls;
