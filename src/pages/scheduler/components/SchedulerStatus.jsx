function SchedulerStatus({ active, label }) {
  return (
    <span className={`scheduler-status ${active ? "scheduler-status-active" : "scheduler-status-inactive"}`}>
      <span className="scheduler-status-dot" />
      {label || (active ? "Active" : "Inactive")}
    </span>
  );
}

export default SchedulerStatus;
