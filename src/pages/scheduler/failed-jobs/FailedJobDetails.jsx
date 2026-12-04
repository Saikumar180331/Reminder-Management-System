import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { getReminderLog } from "../../../services/reminderLogService";
import { formatDisplayDateTime } from "../../../utils/dateUtils";

function FailedJobDetails() {
  const { id } = useParams();
  const [record, setRecord] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    getReminderLog(id)
      .then(setRecord)
      .catch(requestError => setError(requestError.message || "Unable to load failed reminder details."))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return <section className="scheduler-page" role="status">Loading failed reminder details...</section>;
  }
  if (!record || record.status !== "failed") {
    return (
      <section className="scheduler-page">
        <div className="scheduler-empty-state">
          <h2>Failed delivery record not found</h2>
          {error && <p role="alert">{error}</p>}
          <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/failed-jobs">
            Back to Failed Delivery Records
          </Link>
        </div>
      </section>
    );
  }

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div><h2>Failed Delivery Details</h2><p>Reminder record #{record.id}</p></div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/failed-jobs">
          <ArrowLeft size={17} /> Back
        </Link>
      </div>
      <div className="scheduler-panel scheduler-detail-grid">
        <div><span>Reminder ID</span><strong>{record.id}</strong></div>
        <div><span>Item ID</span><strong>{record.item_id}</strong></div>
        <div><span>Item Name</span><strong>{record.item_name}</strong></div>
        <div><span>Employee</span><strong>{record.employee_name}</strong></div>
        <div><span>Employee Email</span><strong>{record.employee_email}</strong></div>
        <div><span>Channel</span><strong>{record.channel}</strong></div>
        <div><span>Scheduled Date &amp; Time</span><strong>{formatDisplayDateTime(`${record.scheduled_date}T${record.scheduled_time}`, "Unavailable", record.timezone_snapshot)}</strong></div>
        <div><span>Expiry Date &amp; Time</span><strong>{formatDisplayDateTime(record.expiry_date, "Unavailable")}</strong></div>
        <div><span>Reminder Rule</span><strong>{record.rule_name}</strong></div>
        <div><span>Failure Status</span><strong>{record.status}</strong></div>
        <div className="scheduler-detail-wide"><span>Failure Reason</span><strong>{record.error_message || "No failure reason recorded."}</strong></div>
      </div>
      <section className="scheduler-panel">
        <h3>Delivery Attempts</h3>
        {record.attempts?.length ? (
          <ul className="reminder-log-attempts">
            {record.attempts.map(attempt => (
              <li key={attempt.id}>
                <strong>Attempt {attempt.attempt_number}: {attempt.status}</strong>
                <span>{formatDisplayDateTime(attempt.attempted_at, "Unavailable", record.timezone_snapshot)}</span>
                {attempt.reason && <p>{attempt.reason}</p>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="scheduler-muted">No delivery attempt details are recorded.</p>
        )}
      </section>
      <p className="scheduler-simulation-note">
        Retry is disabled because this system is operating with all message delivery disabled.
      </p>
    </section>
  );
}

export default FailedJobDetails;
