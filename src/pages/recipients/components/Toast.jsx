import { useEffect } from "react";
import { CheckCircle, X, XCircle } from "lucide-react";

function Toast({ toast, onClose }) {
  useEffect(() => {
    if (!toast) {
      return undefined;
    }

    const timeout = window.setTimeout(onClose, 3500);
    return () => window.clearTimeout(timeout);
  }, [toast, onClose]);

  if (!toast) {
    return null;
  }

  const isError = toast.type === "error";
  const Icon = isError ? XCircle : CheckCircle;

  return (
    <div
      className={`recipient-toast ${isError ? "recipient-toast-error" : "recipient-toast-success"}`}
      role={isError ? "alert" : "status"}
    >
      <Icon size={19} />
      <span>{toast.message}</span>
      <button type="button" aria-label="Dismiss notification" onClick={onClose}>
        <X size={17} />
      </button>
    </div>
  );
}

export default Toast;
