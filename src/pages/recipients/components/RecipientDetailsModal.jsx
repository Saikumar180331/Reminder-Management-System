import { Eye, X } from "lucide-react";
import ChannelStatus from "./ChannelStatus";
import { getRecipientStatus } from "../../../services/recipientService";

function RecipientDetailsModal({
  recipient,
  employee,
  onClose,
  onEdit,
  onOpenDetails
}) {
  if (!recipient) {
    return null;
  }

  const status = getRecipientStatus(recipient, employee);

  return (
    <div
      className="recipient-modal-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        aria-labelledby="recipient-quick-view-title"
        aria-modal="true"
        className="recipient-quick-view"
        role="dialog"
      >
        <header className="recipient-quick-view-header">
          <div>
            <span className="recipient-eyebrow">Recipient overview</span>
            <h2 id="recipient-quick-view-title">
              {recipient.companyName || "Unassigned recipient"}
            </h2>
            <p>{recipient.recipientId} · {recipient.itemName || "Item not assigned"}</p>
          </div>
          <button
            aria-label="Close recipient details"
            className="recipient-modal-close"
            type="button"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>

        <div className="recipient-quick-view-summary">
          <span><strong>Company</strong>{recipient.companyName || "Not assigned"}</span>
          <span><strong>Item</strong>{recipient.itemName || "Not assigned"}</span>
          <span><strong>Employee ID</strong>{recipient.employeeId || "Not assigned"}</span>
          <span><strong>Email</strong>{recipient.email || "Not provided"}</span>
          <span><strong>Mobile</strong>{recipient.mobileNumber || "Not provided"}</span>
          <span>
            <strong>Status</strong>
            <span className={`recipient-badge ${status === "Active" ? "recipient-badge-active" : "recipient-badge-inactive"}`}>
              {status}
            </span>
          </span>
        </div>

        <div className="recipient-channel-grid recipient-quick-view-channels">
          {["email", "sms", "slack"].map(channel => (
            <ChannelStatus
              channel={channel}
              email={recipient.email}
              enabled={Boolean(recipient.channels?.[channel])}
              mobileNumber={recipient.mobileNumber}
              key={channel}
              slackChannel={recipient.slackChannel}
              slackUserId={recipient.slackUserId}
            />
          ))}
        </div>

        <footer className="recipient-modal-actions">
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={onClose}
          >
            Close
          </button>
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={onEdit}
          >
            Edit
          </button>
          <button
            className="recipient-button recipient-button-primary"
            type="button"
            onClick={onOpenDetails}
          >
            <Eye size={16} />
            Full Details
          </button>
        </footer>
      </section>
    </div>
  );
}

export default RecipientDetailsModal;
