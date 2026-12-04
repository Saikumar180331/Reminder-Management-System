import { RotateCcw, X } from "lucide-react";

function ResetTemplateModal({ open, templateName, onCancel, onConfirm }) {
  if (!open) {
    return null;
  }

  return (
    <div className="notification-template-modal-backdrop">
      <section
        aria-labelledby="notification-template-reset-title"
        aria-modal="true"
        className="notification-template-reset-modal"
        role="dialog"
      >
        <button
          aria-label="Close reset confirmation"
          className="notification-template-modal-close"
          onClick={onCancel}
          type="button"
        >
          <X size={18} />
        </button>
        <span className="notification-template-modal-icon"><RotateCcw size={21} /></span>
        <h3 id="notification-template-reset-title">Reset {templateName}?</h3>
        <p>Your customized template will be replaced with its default. This cannot be undone.</p>
        <div className="notification-template-modal-actions">
          <button className="notification-template-button notification-template-button-secondary" onClick={onCancel} type="button">
            Keep Template
          </button>
          <button className="notification-template-button notification-template-button-danger" onClick={onConfirm} type="button">
            Reset to Default
          </button>
        </div>
      </section>
    </div>
  );
}

export default ResetTemplateModal;
