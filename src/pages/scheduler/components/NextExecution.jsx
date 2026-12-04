import { RefreshCw } from "lucide-react";

function NextExecution({ settings }) {
  return (
    <section className="scheduler-panel scheduler-next-execution" aria-label="Continuous automatic execution">
      <span className="scheduler-next-icon"><RefreshCw size={22} /></span>
      <div>
        <span className="scheduler-eyebrow">Automatic execution</span>
        <strong>
          {settings.active
            ? `Continuous — every ${settings.pollIntervalSeconds} seconds`
            : "Automatic scheduler disabled"}
        </strong>
        <p>
          Timezone: {settings.timezone}. The backend worker checks independently of the browser and administrator session.
        </p>
        <p>
          Background worker startup: {settings.backgroundSchedulerEnabled ? "enabled" : "disabled"}.
          {" "}Slack delivery: {settings.slackDeliveryEnabled ? "enabled" : "disabled"}.
        </p>
      </div>
    </section>
  );
}

export default NextExecution;
