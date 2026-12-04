import {
  Activity,
  AlertTriangle,
  Bell,
  CheckSquare,
  Power,
  RefreshCw
} from "lucide-react";
import { Link } from "react-router-dom";
import SchedulerStatus from "./SchedulerStatus";

function SchedulerSummaryCards({ summary }) {
  const cards = [
    { key: "status", label: "Scheduler Status", icon: Power, value: <SchedulerStatus active={summary.active} /> },
    { key: "items", label: "Total Items Checked", icon: CheckSquare, value: summary.totalItemsChecked },
    { key: "due", label: "Reminders Due", icon: Bell, value: summary.remindersDue },
    { key: "processed", label: "Safe Processing Records", icon: Activity, value: summary.notificationsTriggered },
    { key: "failed", label: "Failed Jobs", icon: AlertTriangle, value: summary.failedJobs, link: "/scheduler/failed-jobs" },
    { key: "polling", label: "Polling Interval", icon: RefreshCw, value: summary.pollingInterval }
  ];

  return (
    <section className="scheduler-summary-grid" aria-label="Scheduler summary">
      {cards.map(({ key, label, icon: Icon, value, link }) => (
        <article className={`scheduler-summary-card scheduler-summary-${key}`} key={key}>
          <span className="scheduler-summary-icon"><Icon size={20} /></span>
          <div>
            <span>{label}</span>
            {link ? (
              <Link className="scheduler-summary-value scheduler-summary-link" to={link}>{value}</Link>
            ) : (
              <strong className="scheduler-summary-value">{value}</strong>
            )}
          </div>
        </article>
      ))}
    </section>
  );
}

export default SchedulerSummaryCards;
