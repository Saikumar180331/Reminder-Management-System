import ChannelStatus from "./ChannelStatus";

function ChannelPreferences({ channels, values, onChange }) {
  return (
    <section className="recipient-form-section recipient-form-wide">
      <div className="recipient-form-section-heading">
        <div>
          <h2>Notification Preferences</h2>
          <p>Enable one or more channels for this recipient.</p>
        </div>
      </div>
      <div className="recipient-channel-grid">
        <ChannelStatus
          channel="email"
          email={values.email}
          selectedCompanyEmails={values.selectedCompanyEmails}
          enabled={channels.email}
          onToggle={enabled => onChange("email", enabled)}
        />
        <ChannelStatus
          channel="sms"
          mobileNumber={values.mobileNumber}
          enabled={channels.sms}
          onToggle={enabled => onChange("sms", enabled)}
        />
        <ChannelStatus
          channel="slack"
          slackChannel={values.slackChannel}
          slackUserId={values.slackUserId}
          enabled={channels.slack}
          onToggle={enabled => onChange("slack", enabled)}
        />
      </div>
    </section>
  );
}

export default ChannelPreferences;
