import { NavLink, Outlet } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  CalendarClock,
  CalendarDays,
  ListChecks,
  Settings2
} from "lucide-react";
import "../../styles/scheduler.css";

const schedulerLinks = [
  { to: "/scheduler", label: "Dashboard", icon: CalendarClock, end: true },
  { to: "/scheduler/reminder-rules", label: "Reminder Rules", icon: ListChecks },
  { to: "/scheduler/upcoming-reminders", label: "Upcoming", icon: CalendarDays },
  { to: "/scheduler/execution-history", label: "Execution History", icon: Activity },
  { to: "/scheduler/failed-jobs", label: "Failed Jobs", icon: AlertTriangle },
  { to: "/scheduler/settings", label: "Settings", icon: Settings2 }
];

function Scheduler() {
  return (
    <div className="scheduler-app">
      <header className="scheduler-header">
        <div>
          <span className="scheduler-eyebrow">Reminder automation</span>
          <h1>Scheduler</h1>
          <p>Configure reminder rules and control safe processing or confirmed Slack delivery.</p>
        </div>
        <span className="scheduler-simulation-badge">Slack delivery requires confirmation</span>
      </header>

      <nav aria-label="Scheduler sections" className="scheduler-nav">
        {schedulerLinks.map(({ to, label, icon: Icon, end }) => (
          <NavLink end={end} key={to} to={to}>
            <Icon size={16} />
            {label}
          </NavLink>
        ))}
      </nav>

      <Outlet />
    </div>
  );
}

export default Scheduler;
