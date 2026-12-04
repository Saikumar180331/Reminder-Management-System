import { AlertTriangle, X } from "lucide-react";

function ConfirmationModal({
  open,
  title,
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
  confirmDisabled = false,
  onConfirm,
  onCancel
}) {
  if (!open) {
    return null;
  }

  return (
    <div
      className="scheduler-modal-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) {
          onCancel();
        }
      }}
    >
      <section
        aria-labelledby="scheduler-confirmation-title"
        aria-modal="true"
        className="scheduler-confirmation-modal"
        role="dialog"
      >
        <button
          aria-label="Close confirmation"
          className="scheduler-modal-close"
          type="button"
          onClick={onCancel}
        >
          <X size={18} />
        </button>
        <span className={`scheduler-confirmation-icon ${danger ? "scheduler-confirmation-danger" : ""}`}>
          <AlertTriangle size={22} />
        </span>
        <h2 id="scheduler-confirmation-title">{title}</h2>
        <p>{message}</p>
        <div className="scheduler-modal-actions">
          <button className="scheduler-button scheduler-button-secondary" type="button" onClick={onCancel}>
            {cancelLabel}
          </button>
          <button
            className={`scheduler-button ${danger ? "scheduler-button-danger" : "scheduler-button-primary"}`}
            disabled={confirmDisabled}
            type="button"
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </section>
    </div>
  );
}

export default ConfirmationModal;
