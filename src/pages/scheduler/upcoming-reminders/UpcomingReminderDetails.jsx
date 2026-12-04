import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { getUpcomingReminder } from "../../../services/schedulerService";
import { formatDisplayDateTime } from "../../../utils/dateUtils";

function UpcomingReminderDetails() {
  const { itemId, ruleId } = useParams();
  const [reminder, setReminder] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    getUpcomingReminder(itemId, ruleId)
      .then(setReminder)
      .catch(requestError => setError(requestError.message || "Unable to load reminder details."))
      .finally(() => setLoading(false));
  }, [itemId, ruleId]);

  if (loading) {
    return <section className="scheduler-page" role="status">Loading reminder details...</section>;
  }
  if (!reminder) {
    return (
      <section className="scheduler-page">
        <div className="scheduler-empty-state">
          <h2>Upcoming reminder not found</h2>
          {error && <p role="alert">{error}</p>}
          <Link to="/scheduler/upcoming-reminders">Back to Upcoming Reminders</Link>
        </div>
      </section>
    );
  }

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div><h2>Upcoming Reminder Details</h2><p>{reminder.ruleName}</p></div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/upcoming-reminders">
          <ArrowLeft size={17} /> Back
        </Link>
      </div>
      <div className="scheduler-panel scheduler-detail-grid">
        <div><span>Item ID</span><strong>{reminder.itemCode}</strong></div>
        <div><span>Item Name</span><strong>{reminder.itemName}</strong></div>
        <div><span>Category</span><strong>{reminder.category}</strong></div>
        <div><span>Employee Name</span><strong>{reminder.employeeName}</strong></div>
        <div><span>Expiry Date &amp; Time</span><strong>{formatDisplayDateTime(reminder.expiryDate, "-", reminder.timezone)}</strong></div>
        <div><span>Reminder Rule</span><strong>{reminder.ruleName}</strong></div>
        <div><span>Scheduled Reminder Date &amp; Time</span><strong>{formatDisplayDateTime(reminder.scheduledReminderDate, "-", reminder.timezone)}</strong></div>
        <div><span>Notification Channels</span><strong>{reminder.channels.join(", ") || "None enabled"}</strong></div>
        <div><span>Status</span><strong>{reminder.status}</strong></div>
        <div><span>Delivery</span><strong>No message will be sent in safe mode.</strong></div>
      </div>
      <p className="scheduler-simulation-note">
        This is a calculation from live database records, not a queued or delivered notification.
      </p>
    </section>
  );
}

export default UpcomingReminderDetails;
