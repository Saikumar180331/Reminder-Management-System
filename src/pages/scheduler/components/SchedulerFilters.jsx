import { Filter, Search } from "lucide-react";

function SchedulerFilters({
  search,
  onSearchChange,
  channel,
  onChannelChange,
  startDate,
  onStartDateChange,
  endDate,
  onEndDateChange,
  status,
  onStatusChange
}) {
  return (
    <div className="scheduler-filters">
      <label className="scheduler-search">
        <Search size={17} />
        <input
          aria-label="Search scheduler records"
          placeholder="Search employee, item, ID..."
          type="search"
          value={search}
          onChange={event => onSearchChange(event.target.value)}
        />
      </label>
      {onChannelChange && (
        <label className="scheduler-filter-select">
          <Filter size={15} />
          <select aria-label="Filter by channel" value={channel} onChange={event => onChannelChange(event.target.value)}>
            <option value="All">All channels</option>
            <option value="email">Email</option>
            <option value="sms">SMS</option>
            <option value="slack">Slack</option>
          </select>
        </label>
      )}
      {onStatusChange && (
        <label className="scheduler-filter-select">
          <select aria-label="Filter by status" value={status} onChange={event => onStatusChange(event.target.value)}>
            <option value="All">All statuses</option>
            <option value="Failed (Simulated)">Failed</option>
            <option value="Resolved (Simulated)">Resolved</option>
          </select>
        </label>
      )}
      {onStartDateChange && (
        <label className="scheduler-date-filter">
          <span>From</span>
          <input aria-label="Start date" type="date" value={startDate} onChange={event => onStartDateChange(event.target.value)} />
        </label>
      )}
      {onEndDateChange && (
        <label className="scheduler-date-filter">
          <span>To</span>
          <input aria-label="End date" type="date" value={endDate} onChange={event => onEndDateChange(event.target.value)} />
        </label>
      )}
    </div>
  );
}

export default SchedulerFilters;
