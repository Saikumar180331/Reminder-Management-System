import {
  generateNotification,
  SETTINGS_PREVIEW_PLACEHOLDERS
} from "../../../utils/templateUtils";

const DEMO_EMPLOYEE = {
  name: "Alex Morgan",
  email: "alex@example.com"
};
const DEMO_ITEM = {
  item_name: "Laptop",
  expiry_date: "2026-12-10T10:22:00"
};
const DEMO_INTERVAL = "1 Month Before";
const DAILY_DEMO_INTERVAL = "Before 20 Days";
const EXPIRY_DEMO_INTERVAL = "On Expiry Date";

function TemplatePreview({ channel, template, companyName, timeZone }) {
  const displayCompanyName = companyName?.trim() || "Reminder Management System";
  const generated = generateNotification(
    template,
    channel === "slack" ? {} : DEMO_EMPLOYEE,
    DEMO_ITEM,
    DEMO_INTERVAL,
    displayCompanyName,
    SETTINGS_PREVIEW_PLACEHOLDERS,
    timeZone
  );
  const dailyGenerated = generateNotification(
    template,
    channel === "slack" ? {} : DEMO_EMPLOYEE,
    DEMO_ITEM,
    DAILY_DEMO_INTERVAL,
    displayCompanyName,
    SETTINGS_PREVIEW_PLACEHOLDERS,
    timeZone
  );
  const expiryGenerated = generateNotification(
    template,
    channel === "slack" ? {} : DEMO_EMPLOYEE,
    DEMO_ITEM,
    EXPIRY_DEMO_INTERVAL,
    displayCompanyName,
    SETTINGS_PREVIEW_PLACEHOLDERS,
    timeZone
  );

  return (
    <section className={`notification-template-preview notification-template-preview-${channel}`}>
      <div className="notification-template-preview-heading">
        <div>
          <span className="notification-template-preview-label">Live preview</span>
          <h4>{channel === "email" ? "Email message" : channel === "sms" ? "SMS message" : "Slack message"}</h4>
        </div>
        <span className="notification-template-demo-badge">Demonstration data</span>
      </div>
      {channel === "email" && (
        <div className="notification-template-email-preview">
          <div><span>From</span><strong>{displayCompanyName}</strong></div>
          <div><span>Subject</span><strong>{generated.subject}</strong></div>
          <pre>{generated.message}</pre>
        </div>
      )}
      <div className="notification-template-preview-intervals">
        <p><strong>DAILY preview:</strong> {dailyGenerated.message}</p>
        <p><strong>Expiry-day preview:</strong> {expiryGenerated.message}</p>
      </div>
      {channel === "sms" && (
        <div className="notification-template-sms-preview">
          <pre>{generated.message}</pre>
        </div>
      )}
      {channel === "slack" && (
        <div className="notification-template-slack-preview">
          <div className="notification-template-slack-avatar">R</div>
          <div className="notification-template-slack-message">
            <strong>{displayCompanyName} <small>APP</small></strong>
            <pre>{generated.message}</pre>
          </div>
        </div>
      )}
      <p className="notification-template-preview-note">
        Preview values are examples only. Saved placeholders are not replaced.
      </p>
    </section>
  );
}

export default TemplatePreview;
