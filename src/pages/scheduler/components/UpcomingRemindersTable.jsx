import { Eye } from "lucide-react";
import { Link } from "react-router-dom";
import { formatDisplayDateTime } from "../../../utils/dateUtils";

function UpcomingRemindersTable({ reminders }) {
  return (
    <div className="scheduler-table-scroll">
      <table className="scheduler-table">
        <thead>
          <tr><th>Employee</th><th>Item</th><th>Expiry Date &amp; Time</th><th>Reminder Rule</th><th>Scheduled Reminder Date &amp; Time</th><th>Channels</th><th>Status</th><th>Details</th></tr>
        </thead>
        <tbody>
          {reminders.length ? reminders.map((reminder, index) => (
            <tr key={`${reminder.itemId}-${reminder.ruleId}-${index}`}>
              <td>{reminder.employeeName}</td>
              <td>{reminder.itemName}</td>
              <td>{formatDisplayDateTime(reminder.expiryDate, "-", reminder.timezone)}</td>
              <td>{reminder.ruleName}</td>
              <td>{formatDisplayDateTime(reminder.scheduledReminderDate, "-", reminder.timezone)}</td>
              <td>
                {reminder.channels.length
                  ? reminder.channels.map(channel => <span className="scheduler-channel-tag" key={channel}>{channel}</span>)
                  : <span className="scheduler-muted">None</span>}
              </td>
              <td><span className="scheduler-badge scheduler-badge-muted">{reminder.status}</span></td>
              <td>
                <Link
                  aria-label={`View ${reminder.itemName} reminder`}
                  className="scheduler-icon-link"
                  to={`/scheduler/upcoming-reminders/${encodeURIComponent(String(reminder.itemId))}/${encodeURIComponent(reminder.ruleId)}`}
                >
                  <Eye size={16} />
                </Link>
              </td>
            </tr>
          )) : (
            <tr><td className="scheduler-empty-cell" colSpan="8">
              No upcoming reminders from the current Items, Recipients, and enabled rules.
              {" "}<Link to="/items">Review items</Link>
            </td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export default UpcomingRemindersTable;
