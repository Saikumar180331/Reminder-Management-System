import { Filter, Search } from "lucide-react";

function RecipientFilters({
  search,
  channel,
  status,
  sort,
  onSearchChange,
  onChannelChange,
  onStatusChange,
  onSortChange
}) {
  return (
    <div className="recipient-filters">
      <label className="recipient-search">
        <Search size={18} />
        <input
          aria-label="Search recipients"
          placeholder="Search company, item, employee ID, email, or phone..."
          type="search"
          value={search}
          onChange={event => onSearchChange(event.target.value)}
        />
      </label>

      <label className="recipient-filter-select">
        <Filter size={16} />
        <select
          aria-label="Filter by notification channel"
          value={channel}
          onChange={event => onChannelChange(event.target.value)}
        >
          <option value="All">All channels</option>
          <option value="email">Email</option>
          <option value="sms">SMS</option>
          <option value="slack">Slack</option>
        </select>
      </label>

      <label className="recipient-filter-select">
        <select
          aria-label="Filter by recipient status"
          value={status}
          onChange={event => onStatusChange(event.target.value)}
        >
          <option value="All">All statuses</option>
          <option value="Active">Active</option>
          <option value="Inactive">Inactive</option>
        </select>
      </label>

      <label className="recipient-filter-select recipient-sort-select">
        <span>Sort</span>
        <select
          aria-label="Sort recipients"
          value={sort}
          onChange={event => onSortChange(event.target.value)}
        >
          <option value="created-desc">Newest first</option>
          <option value="created-asc">Oldest first</option>
          <option value="name-asc">Name A–Z</option>
          <option value="name-desc">Name Z–A</option>
        </select>
      </label>
    </div>
  );
}

export default RecipientFilters;
