import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import {
  formatSchedulerDateTime,
  getSchedulerRun
} from "../../../services/schedulerService";

function ExecutionDetails() {
  const { id } = useParams();
  const [execution, setExecution] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    getSchedulerRun(id)
      .then(setExecution)
      .catch(requestError => setError(requestError.message || "Unable to load execution details."))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return <section className="scheduler-page" role="status">Loading execution details...</section>;
  }
  if (!execution) {
    return (
      <section className="scheduler-page">
        <div className="scheduler-empty-state">
          <h2>Execution not found</h2>
          {error && <p role="alert">{error}</p>}
          <Link to="/scheduler/execution-history">Back to History</Link>
        </div>
      </section>
    );
  }

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div><h2>Execution Details</h2><p>{execution.executionType} safe-processing run</p></div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/execution-history">
          <ArrowLeft size={17} /> Back to History
        </Link>
      </div>
      <div className="scheduler-panel scheduler-detail-grid">
        <div><span>Execution ID</span><strong>{execution.id}</strong></div>
        <div><span>Execution Date &amp; Time</span><strong>{formatSchedulerDateTime(execution.executedAt, execution.timezone)}</strong></div>
        <div><span>Items Checked</span><strong>{execution.totalItemsChecked}</strong></div>
        <div><span>Reminders Found</span><strong>{execution.remindersFound}</strong></div>
        <div><span>Safe Processing Records</span><strong>{execution.notificationsProcessed}</strong></div>
        <div><span>Delivered Attempts</span><strong>{execution.successfulNotifications}</strong></div>
        <div><span>Failed Attempts</span><strong>{execution.failedNotifications}</strong></div>
        <div><span>Duplicate Records Skipped</span><strong>{execution.skippedDuplicates || 0}</strong></div>
        <div><span>Processing Status</span><strong>{execution.executionStatus}</strong></div>
        <div className="scheduler-detail-wide">
          <span>Delivery</span>
          <strong>No Email, SMS, or Slack messages were sent.</strong>
        </div>
        {execution.errorMessage && (
          <div className="scheduler-detail-wide">
            <span>Result</span><strong>{execution.errorMessage}</strong>
          </div>
        )}
      </div>
      <p className="scheduler-simulation-note">
        Safe processing records are not delivery attempts.
      </p>
    </section>
  );
}

export default ExecutionDetails;
