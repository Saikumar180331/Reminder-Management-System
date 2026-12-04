import { Eye } from "lucide-react";
import { Link } from "react-router-dom";
import { formatDisplayDateTime } from "../../../utils/dateUtils";

function FailedJobsTable({ jobs, onView }) {
  return (
    <div className="scheduler-table-scroll">
      <table className="scheduler-table">
        <thead>
          <tr><th>Reminder ID</th><th>Employee</th><th>Item</th><th>Channel</th><th>Scheduled Date &amp; Time</th><th>Error Message</th><th>Actions</th></tr>
        </thead>
        <tbody>
          {jobs.length ? jobs.map(job => (
            <tr key={job.id}>
              <td><Link className="scheduler-id-link" to={`/scheduler/failed-jobs/${job.id}`}>{job.id}</Link></td>
              <td>{job.employee_name}</td>
              <td>{job.item_name}</td>
              <td><span className="scheduler-channel-tag">{job.channel}</span></td>
              <td>{formatDisplayDateTime(`${job.scheduled_date}T${job.scheduled_time}`, "Unavailable", job.timezone_snapshot)}</td>
              <td className="scheduler-error-cell">{job.error_message || "No failure reason recorded."}</td>
              <td>
                <div className="scheduler-row-actions">
                  <button aria-label={`View failed reminder ${job.id}`} title="View" type="button" onClick={() => onView(job)}>
                    <Eye size={16} />
                  </button>
                </div>
              </td>
            </tr>
          )) : (
            <tr><td className="scheduler-empty-cell" colSpan="7">No failed delivery records match these filters.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export default FailedJobsTable;
