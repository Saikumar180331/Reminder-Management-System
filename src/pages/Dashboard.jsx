import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useEmployees } from "../context/useEmployees";
import { getDashboardSummary } from "../services/dashboardService";
import {
  classifyExpiringItems
} from "../utils/expiryTimelineUtils";
import { formatDisplayDateTime } from "../utils/dateUtils";
import ExpiryTimeline from "./dashboard/ExpiryTimeline";
import "../styles/dashboard.css";

function Dashboard() {
  const { employees } = useEmployees();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    getDashboardSummary({ signal: controller.signal })
      .then(result => {
        setData(result);
        setError("");
      })
      .catch(requestError => {
        if (requestError.name !== "AbortError") {
          setError(requestError.message || "Unable to load Dashboard data.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, []);

  const classification = useMemo(() => {
    if (!data) {
      return null;
    }
    return classifyExpiringItems(data.timelineItems, { timeZone: data.timezone });
  }, [data]);

  const cards = data ? [
    ["Total Employees", data.summary.total_employees, "/employees"],
    ["Total Items", data.summary.total_items, "/items"],
    ["Active Recipients", data.summary.active_recipients, "/recipients"],
    ["Expired Items", data.summary.expired_items, "/items"],
    ["Items Expiring Soon", data.summary.expiring_soon, "/calendar"],
    ["Upcoming Expiries", data.summary.upcoming_expiries, "/calendar"],
    ["Reminder Processing Records", data.summary.reminder_processing_records, "/reminder-log"],
    ["Delivered Attempts", data.summary.successful_delivery_attempts, "/reminder-log"],
    ["Failed Attempts", data.summary.failed_delivery_attempts, "/reminder-log"]
  ] : [];

  if (loading) {
    return <div className="dashboard-loading" role="status">Loading Dashboard data...</div>;
  }

  if (!data) {
    return (
      <div className="dashboard-error" role="alert">
        {error || "Dashboard data is unavailable."}
      </div>
    );
  }

  return (
    <main className="dashboard-page">
      <header className="dashboard-heading">
        <div>
          <p>{`All displayed times use ${data.timezone}.`}</p>
        </div>
      </header>

      {error && <div className="dashboard-error" role="alert">{error}</div>}
      {!data.remindersEnabled && (
        <div className="dashboard-notice" role="status">
          Reminders are disabled in application settings. Existing records remain visible.
        </div>
      )}

      <section className="dashboard-summary-grid" aria-label="System summary">
        {cards.map(([label, value, to]) => (
          <Link className="dashboard-summary-card" key={label} to={to}>
            <span>{label}</span>
            <strong>{Number(value || 0).toLocaleString()}</strong>
          </Link>
        ))}
      </section>

      <section className="dashboard-content-card">
        <header className="dashboard-section-heading">
          <div>
            <h2>Upcoming Deadlines</h2>
            <p>Items expiring in the next 90 days.</p>
          </div>
          <Link to="/calendar">Open Calendar</Link>
        </header>
        {data.upcomingDeadlines.length ? (
          <div className="dashboard-table-scroll">
            <table className="dashboard-table">
              <thead>
                <tr>
                  <th>Item</th>
                  <th>Item ID</th>
                  <th>Employee</th>
                  <th>Expiry Date &amp; Time</th>
                  <th>Days Remaining</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {data.upcomingDeadlines.map(item => (
                  <tr key={item.id}>
                    <td><Link to={`/items/view/${item.id}`}>{item.itemName}</Link></td>
                    <td>{item.itemId}</td>
                    <td>{item.employeeName}</td>
                    <td>{formatDisplayDateTime(item.expiryDate, "Unavailable", data.timezone)}</td>
                    <td>{item.daysRemaining}</td>
                    <td><span className={`dashboard-status dashboard-status-${item.status.toLowerCase().replaceAll(" ", "-")}`}>{item.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="dashboard-empty">No upcoming deadlines in the next 90 days.</p>
        )}
      </section>

      {classification && (
        <ExpiryTimeline
          classification={classification}
          employees={employees}
        />
      )}
    </main>
  );
}

export default Dashboard;
