import { Eye } from "lucide-react";
import { Link } from "react-router-dom";
import { formatSchedulerDateTime } from "../../../services/schedulerService";

function ExecutionHistoryTable({ executions }) {
  return (
    <div className="scheduler-table-scroll">
      <table className="scheduler-table">
        <thead>
          <tr><th>Execution ID</th><th>Date &amp; Time</th><th>Items Checked</th><th>Reminders Found</th><th>Processing Records</th><th>Delivered Attempts</th><th>Failed Attempts</th><th>Status</th><th>Details</th></tr>
        </thead>
        <tbody>
          {executions.length ? executions.map(execution => (
            <tr key={execution.id}>
              <td><Link className="scheduler-id-link" to={`/scheduler/execution-history/${execution.id}`}>{execution.id}</Link></td>
              <td>{formatSchedulerDateTime(execution.executedAt, execution.timezone)}</td>
              <td>{execution.totalItemsChecked}</td>
              <td>{execution.remindersFound}</td>
              <td>{execution.notificationsProcessed}</td>
              <td>{execution.successfulNotifications}</td>
              <td>{execution.failedNotifications}</td>
              <td><span className="scheduler-badge scheduler-badge-muted">{execution.executionStatus}</span></td>
              <td><Link aria-label={`View execution ${execution.id}`} className="scheduler-icon-link" to={`/scheduler/execution-history/${execution.id}`}><Eye size={16} /></Link></td>
            </tr>
          )) : (
            <tr><td className="scheduler-empty-cell" colSpan="9">No executions yet. Run safe processing to create history.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export default ExecutionHistoryTable;
