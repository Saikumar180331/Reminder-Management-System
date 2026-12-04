import { useEffect, useState } from "react";
import {
  confirmItemRenewal,
  previewItemRenewal,
} from "../../services/renewalService";
import { getCalendarSettings } from "../../services/calendarService";
import {
  formatDisplayDateTime,
  getDateTimeInputValue,
  getZonedDateTimeInputValue,
  normalizeDateTimeInput
} from "../../utils/dateUtils";

function MarkAsRenewedModal({ item, onCancel, onConfirmed }) {
  const [method, setMethod] = useState("extend_existing_expiry");
  const [renewalDate, setRenewalDate] = useState("");
  const [manualExpiry, setManualExpiry] = useState(
    getDateTimeInputValue(item?.expiry_date)
  );
  const [appTimezone, setAppTimezone] = useState("");
  const [duration, setDuration] = useState(
    item?.renewal_duration_years || 1,
  );
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    getCalendarSettings()
      .then(settings => {
        if (active) {
          setAppTimezone(settings.timezone);
          setRenewalDate(
            getZonedDateTimeInputValue(new Date(), settings.timezone)
          );
        }
      })
      .catch(settingsError => {
        if (active) {
          setError(settingsError.message || "Unable to load application timezone.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;

    const loadPreview = async () => {
      if (!appTimezone) return;
      try {
        const payload = {
          renewal_method: method,
          renewal_duration_years: Number(duration),
          ...(method === "renewal_date"
            ? { renewal_date: normalizeDateTimeInput(renewalDate) }
            : {}),
          ...(method === "manual"
            ? { manual_expiry_date: normalizeDateTimeInput(manualExpiry) }
            : {}),
        };
        const result = await previewItemRenewal(item.id, payload);
        if (active) setPreview(result);
      } catch (previewError) {
        if (active) {
          setPreview(null);
          setError(previewError.message);
        }
      }
    };

    loadPreview();
    return () => {
      active = false;
    };
  }, [item.id, method, renewalDate, manualExpiry, duration, appTimezone]);

  const handleConfirm = async () => {
    if (submitting) return;
    setSubmitting(true);
    setError("");
    try {
      const payload = {
        renewal_method: method,
        renewal_duration_years: Number(duration),
        expected_expiry_date: item.expiry_date,
        ...(method === "renewal_date"
          ? { renewal_date: normalizeDateTimeInput(renewalDate) }
          : {}),
        ...(method === "manual"
          ? { manual_expiry_date: normalizeDateTimeInput(manualExpiry) }
          : {}),
      };
      const result = await confirmItemRenewal(item.id, payload);
      onConfirmed(result);
    } catch (confirmError) {
      setError(confirmError.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="renewal-modal-backdrop" role="presentation">
      <div
        className="renewal-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="renewal-modal-title"
      >
        <h2 id="renewal-modal-title">Confirm Certificate Renewal</h2>
        {error && <div className="error-message">{error}</div>}

        <div className="renewal-summary">
          <p><strong>Employee:</strong> {item.employee_name}</p>
          <p><strong>Certificate:</strong> {item.item_name}</p>
          <p><strong>Current issue date:</strong> {formatDisplayDateTime(item.issue_date, "-", appTimezone)}</p>
          <p><strong>Current expiry date:</strong> {formatDisplayDateTime(item.expiry_date, "-", appTimezone)}</p>
          <p>
            <strong>Proposed new expiry date:</strong>{" "}
            {preview ? formatDisplayDateTime(preview.proposed_new_expiry_date, "-", appTimezone) : "-"}
          </p>
        </div>

        <label>
          Renewal calculation method
          <select value={method} onChange={(event) => setMethod(event.target.value)}>
            <option value="extend_existing_expiry">Extend the existing expiry date</option>
            <option value="renewal_date">Calculate from actual renewal date</option>
            <option value="manual">Enter a new expiry date manually</option>
          </select>
        </label>

        <label>
          Renewal duration (years)
          <input
            type="number"
            min="1"
            max="100"
            value={duration}
            onChange={(event) => setDuration(event.target.value)}
          />
        </label>

        {method === "renewal_date" && (
          <label>
            Actual renewal date &amp; time
            <input
              type="datetime-local"
              step="1"
              value={renewalDate}
              onChange={(event) => setRenewalDate(event.target.value)}
            />
          </label>
        )}

        {method === "manual" && (
          <label>
            New expiry date &amp; time
            <input
              type="datetime-local"
              step="1"
              value={manualExpiry}
              min={getDateTimeInputValue(item?.issue_date)}
              onChange={(event) => setManualExpiry(event.target.value)}
            />
          </label>
        )}
        <p className="item-form-timezone">
          Times use the configured application timezone: {appTimezone || "Loading..."}
        </p>

        <div className="renewal-modal-actions">
          <button type="button" className="secondary-btn" onClick={onCancel} disabled={submitting}>
            Cancel
          </button>
          <button
            type="button"
            className="primary-btn"
            onClick={handleConfirm}
            disabled={submitting || !preview || !appTimezone}
          >
            {submitting ? "Confirming..." : "Confirm Renewal"}
          </button>
        </div>
      </div>
    </div>
  );
}

export default MarkAsRenewedModal;
