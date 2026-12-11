import { useEffect, useState } from "react";
import { ArrowLeft, CalendarDays, Mail, Pencil, UserRound, UsersRound } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import ChannelStatus from "./components/ChannelStatus";
import { getRecipientById } from "../../services/recipientApiService";
import { getRecipientStatus as resolveRecipientStatus } from "../../services/recipientService";
import { formatDisplayDateTime } from "../../utils/dateUtils";
import "../../styles/recipients.css";

function formatCreatedDate(value) {
  const dateTime = typeof value === "number" ? new Date(value) : value;
  return formatDisplayDateTime(dateTime, "Not available");
}

function RecipientDetails() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [loadedDetails, setLoadedDetails] = useState(null);

  useEffect(() => {
    let isMounted = true;

    getRecipientById(id)
      .then(result => {
        if (isMounted) {
          setLoadedDetails({ id, recipient: result, error: "" });
        }
      })
      .catch(error => {
        console.error("Unable to load recipient details:", error);
        if (isMounted) {
          setLoadedDetails({
            id,
            recipient: null,
            error: error instanceof Error
              ? error.message
              : "Unable to load recipient details."
          });
        }
      });

    return () => {
      isMounted = false;
    };
  }, [id]);

  const loading = loadedDetails?.id !== id;
  const recipient = loading ? null : loadedDetails.recipient;
  const loadError = loading ? "" : loadedDetails.error;

  if (loading) {
    return (
      <main className="recipients-page recipient-editor-page">
        <div className="recipient-inline-note" role="status">
          Loading recipient details...
        </div>
      </main>
    );
  }

  if (!recipient) {
    return (
      <main className="recipients-page recipient-editor-page">
        <div className="recipient-not-found">
          <h1>{loadError ? "Unable to load recipient" : "Recipient not found"}</h1>
          <p role={loadError ? "alert" : undefined}>
            {loadError || "This recipient may have been deleted."}
          </p>
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={() => navigate("/recipients")}
          >
            <ArrowLeft size={17} />
            Back to Recipients
          </button>
        </div>
      </main>
    );
  }

  const employee = {
    id: recipient.employeeId,
    name: recipient.employeeName,
    email: recipient.employeeEmail,
    phone: recipient.mobileNumber
  };
  const status = resolveRecipientStatus(recipient, employee);
  const employeeName = employee.name || "Not assigned";
  const employeeEmail = employee.email;
  const employeePhone = employee.phone;

  return (
    <main className="recipients-page recipient-details-page">
      <header className="recipients-page-header">
        <div>
          <span className="recipient-eyebrow">Recipients &amp; Channels</span>
          <h1>{recipient.companyName || "Unassigned recipient"}</h1>
          <p>Company, item, and notification channel configuration.</p>
        </div>
        <div className="recipient-header-actions">
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={() => navigate("/recipients")}
          >
            <ArrowLeft size={17} />
            Back
          </button>
          <button
            className="recipient-button recipient-button-primary"
            type="button"
            onClick={() => navigate(`/recipients/edit/${recipient.id}`)}
          >
            <Pencil size={17} />
            Edit Recipient
          </button>
        </div>
      </header>

      <section className="recipient-detail-section">
        <div className="recipient-detail-section-title">
          <UserRound size={19} />
          <div><h2>Recipient Information</h2><p>Company, item, and contact information</p></div>
        </div>
        <div className="recipient-detail-grid">
          <DetailItem label="Recipient ID" value={recipient.recipientId} />
          <DetailItem label="Company" value={recipient.companyName} />
          <DetailItem label="Item" value={recipient.itemName} />
          <DetailItem label="Email Address" value={recipient.email} />
          <DetailItem label="Mobile Number" value={recipient.mobileNumber} />
          <DetailItem label="Status">
            <span className={`recipient-badge ${status === "Active" ? "recipient-badge-active" : "recipient-badge-inactive"}`}>
              {status}
            </span>
          </DetailItem>
          <DetailItem label="Created Date & Time" value={formatCreatedDate(recipient.createdAt)} />
        </div>
      </section>

      <section className="recipient-detail-section">
        <div className="recipient-detail-section-title">
          <UsersRound size={19} />
          <div><h2>Employee Information</h2><p>Optional employee association</p></div>
        </div>
        <div className="recipient-detail-grid">
          <DetailItem label="Employee ID" value={recipient.employeeId} />
          <DetailItem label="Employee Name" value={employeeName} />
          <DetailItem label="Employee Email" value={employeeEmail} />
          <DetailItem label="Employee Mobile" value={employeePhone} />
        </div>
      </section>

      <section className="recipient-detail-section">
        <div className="recipient-detail-section-title">
          <Mail size={19} />
          <div><h2>Channel Configuration</h2><p>Frontend status only; no message delivery is connected.</p></div>
        </div>
        <div className="recipient-channel-grid">
          {["email", "sms", "slack"].map(channel => (
            <ChannelStatus
              channel={channel}
              email={recipient.email}
              enabled={Boolean(recipient.channels?.[channel])}
              key={channel}
              mobileNumber={recipient.mobileNumber}
              slackChannel={recipient.slackChannel}
              slackUserId={recipient.slackUserId}
            />
          ))}
        </div>
      </section>

      <section className="recipient-detail-section">
        <div className="recipient-detail-section-title">
          <UsersRound size={19} />
          <div>
            <h2>Enabled Notification Channels</h2>
            <p>Only selected channels are enabled for future notification workflows.</p>
          </div>
        </div>
        <div className="recipient-enabled-channel-list">
          {["Email", "SMS", "Slack"]
            .filter(channel => recipient.channels?.[channel.toLowerCase()])
            .map(channel => (
              <span className="recipient-channel-chip" key={channel}>{channel}</span>
            ))}
          {!Object.values(recipient.channels || {}).some(Boolean) && (
            <span className="recipient-muted">No channels are enabled.</span>
          )}
        </div>
      </section>

      <div className="recipient-created-note">
        <CalendarDays size={16} />
        Created {formatCreatedDate(recipient.createdAt)}
      </div>
    </main>
  );
}

function DetailItem({ label, value, children }) {
  return (
    <div className="recipient-detail-item">
      <span>{label}</span>
      <strong>{children || value || "Not provided"}</strong>
    </div>
  );
}

export default RecipientDetails;
