import { Hash, Mail, MessageSquare } from "lucide-react";

const CHANNEL_INFO = {
  email: {
    label: "Email",
    icon: Mail,
    primaryLabel: "Recipient email",
    configurationLabel: "Email configuration status",
    connectionLabel: "Connection status"
  },
  sms: {
    label: "SMS",
    icon: MessageSquare,
    primaryLabel: "Mobile number",
    configurationLabel: "SMS configuration status",
    connectionLabel: "SMS provider status"
  },
  slack: {
    label: "Slack",
    icon: Hash,
    primaryLabel: "Slack user ID",
    configurationLabel: "Slack configuration status",
    connectionLabel: "Slack bot connection status"
  }
};

function ChannelStatus({
  channel,
  enabled,
  email,
  selectedCompanyEmails,
  mobileNumber,
  slackUserId,
  slackChannel,
  onToggle
}) {
  const info = CHANNEL_INFO[channel];
  const Icon = info.icon;
  const primaryValue = {
    email: Array.isArray(selectedCompanyEmails) && selectedCompanyEmails.length
      ? selectedCompanyEmails.join(", ")
      : "",
    sms: mobileNumber,
    slack: slackUserId
  }[channel];
  const secondaryValue = channel === "slack" ? slackChannel : "";
  const configurationStatus = enabled
    ? channel === "email"
      ? Array.isArray(selectedCompanyEmails) && selectedCompanyEmails.length
        ? "Configured"
        : "Not Configured"
      : primaryValue
        ? "Configuration Required"
        : "Not Configured"
    : "Disabled";
  const connectionStatus = enabled
    ? channel === "sms"
      ? "Provider Not Configured"
      : "Not Connected"
    : "Disabled";

  return (
    <article className={`recipient-channel-card recipient-channel-${channel}`}>
      <header className="recipient-channel-card-header">
        <div className="recipient-channel-title">
          <span className="recipient-channel-icon"><Icon size={18} /></span>
          <h3>{info.label}</h3>
        </div>
        {onToggle ? (
          <label className="recipient-toggle">
            <input
              aria-label={`${info.label} enabled`}
              checked={enabled}
              type="checkbox"
              onChange={event => onToggle(event.target.checked)}
            />
            <span>{enabled ? "Enabled" : "Disabled"}</span>
          </label>
        ) : (
          <span className={`recipient-badge ${enabled ? "recipient-badge-active" : "recipient-badge-inactive"}`}>
            {enabled ? "Enabled" : "Disabled"}
          </span>
        )}
      </header>

      <dl className="recipient-channel-details">
        <div>
          <dt>{info.primaryLabel}</dt>
          <dd>{primaryValue || "Not provided"}</dd>
        </div>
        {channel === "slack" && (
          <div>
            <dt>Slack channel</dt>
            <dd>{secondaryValue || "Not provided"}</dd>
          </div>
        )}
        <div>
          <dt>{info.configurationLabel}</dt>
          <dd>{configurationStatus}</dd>
        </div>
        <div>
          <dt>{info.connectionLabel}</dt>
          <dd>{connectionStatus}</dd>
        </div>
      </dl>
      <p className="recipient-channel-note">
        Delivery is not connected in this frontend configuration.
      </p>
    </article>
  );
}

export default ChannelStatus;
