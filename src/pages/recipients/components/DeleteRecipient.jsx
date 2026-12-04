import { AlertTriangle, Trash2, X } from "lucide-react";

function DeleteRecipient({ recipient, onCancel, onConfirm }) {
  if (!recipient) {
    return null;
  }

  return (
    <div
      className="recipient-modal-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) {
          onCancel();
        }
      }}
    >
      <section
        aria-labelledby="delete-recipient-title"
        aria-modal="true"
        className="recipient-confirm-modal"
        role="dialog"
      >
        <button
          aria-label="Close confirmation"
          className="recipient-modal-close"
          type="button"
          onClick={onCancel}
        >
          <X size={18} />
        </button>
        <span className="recipient-confirm-icon"><AlertTriangle size={25} /></span>
        <h2 id="delete-recipient-title">Delete recipient?</h2>
        <p>
          Delete <strong>{recipient.recipientName}</strong> from recipients?
          The associated employee will not be changed.
        </p>
        <div className="recipient-modal-actions">
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            className="recipient-button recipient-button-danger"
            type="button"
            onClick={onConfirm}
          >
            <Trash2 size={16} />
            Delete
          </button>
        </div>
      </section>
    </div>
  );
}

export default DeleteRecipient;
