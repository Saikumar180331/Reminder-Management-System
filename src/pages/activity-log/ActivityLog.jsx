import { useEffect, useMemo, useState } from "react";
import {
  Activity,
  Bell,
  CalendarDays,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Clock,
  Download,
  Eye,
  Filter,
  Mail,
  Package,
  RefreshCw,
  Search,
  Settings,
  ShieldCheck,
  UserRound,
  UsersRound,
  X
} from "lucide-react";
import {
  exportActivityLogs,
  getActivityLog,
  getActivityLogFilters,
  getActivityLogs,
  resetActivityLogs
} from "../../services/activityLogService";
import {
  DISPLAY_TIME_ZONE,
  formatDatesInText,
  formatDisplayDateTime
} from "../../utils/dateUtils";
import "../../styles/activity-log.css";

const PAGE_SIZE = 10;

const CATEGORY_ICONS = {
  Employees: UserRound,
  Items: Package,
  Recipients: UsersRound,
  Reminders: Clock,
  Notifications: Mail,
  Authentication: ShieldCheck,
  Scheduler: CalendarClock,
  Settings,
  Other: Bell
};

function formatDateTime(value) {
  const timestamp = Number(value);
  if (!Number.isFinite(timestamp)) {
    return "Not available";
  }

  return formatDisplayDateTime(
    new Date(timestamp),
    "Not available",
    DISPLAY_TIME_ZONE
  );
}

function getFilenameDate(timeZone) {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function escapeCSV(value) {
  let text = String(value ?? "");
  if (/^[\s]*[=+\-@]/.test(text)) {
    text = `'${text}`;
  }
  return `"${text.replace(/"/g, '""')}"`;
}

function getCategoryClass(category) {
  return String(category || "other").toLowerCase().replace(/\s+/g, "-");
}

function formatNotificationStatus(status) {
  return String(status || "")
    .replace(/_/g, " ")
    .replace(/\b\w/g, letter => letter.toUpperCase());
}

function formatActivityDetails(details, sourceTimeZone) {
  const timeZone = details.timezone_snapshot || sourceTimeZone;
  const formatted = Object.fromEntries(
    Object.entries(details).map(([key, value]) => [
      key,
      typeof value === "string" ? formatDatesInText(value, timeZone) : value
    ])
  );
  if (
    typeof details.scheduled_date === "string" &&
    typeof details.scheduled_time === "string"
  ) {
    formatted.scheduled_date = formatDisplayDateTime(
      `${details.scheduled_date}T${details.scheduled_time}`,
      "Not available",
      timeZone
    );
  }
  return formatted;
}

function ActivityLog() {
  const [activities, setActivities] = useState([]);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [typeFilter, setTypeFilter] = useState("All");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [currentPage, setCurrentPage] = useState(1);
  const [totalRecords, setTotalRecords] = useState(0);
  const [matchingRecords, setMatchingRecords] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [filters, setFilters] = useState({
    categories: [],
    actions: [],
    timezone: "UTC"
  });
  const [loading, setLoading] = useState(true);
  const [resetting, setResetting] = useState(false);
  const [filtersLoading, setFiltersLoading] = useState(true);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [selectedActivity, setSelectedActivity] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

  const requestFilters = useMemo(() => ({
    search: debouncedSearch,
    category: categoryFilter === "All" ? "" : categoryFilter,
    action: typeFilter === "All" ? "" : typeFilter,
    startDate,
    endDate
  }), [debouncedSearch, categoryFilter, typeFilter, startDate, endDate]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setCurrentPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    const controller = new AbortController();

    getActivityLogFilters({ signal: controller.signal })
      .then(result => {
        setFilters({
          categories: result.categories || [],
          actions: result.actions || [],
          timezone: result.timezone
        });
        setError("");
      })
      .catch(requestError => {
        if (requestError.name !== "AbortError") {
          setError(requestError.message || "Unable to load Activity Log settings.");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setFiltersLoading(false);
        }
      });

    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();

    getActivityLogs(
      { ...requestFilters, page: currentPage, pageSize: PAGE_SIZE },
      { signal: controller.signal }
    )
      .then(result => {
        setActivities(result.records);
        setMatchingRecords(result.total);
        setTotalRecords(result.totalRecords);
        setTotalPages(result.totalPages);
        setError("");
      })
      .catch(requestError => {
        if (requestError.name !== "AbortError") {
          setError(requestError.message || "Unable to load Activity Log records.");
          setActivities([]);
          setMatchingRecords(0);
          setTotalPages(1);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [requestFilters, currentPage, refreshKey]);

  useEffect(() => {
    if (!selectedActivity) {
      return undefined;
    }

    const closeOnEscape = event => {
      if (event.key === "Escape") {
        setSelectedActivity(null);
      }
    };
    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedActivity]);

  const updateFilter = setter => value => {
    setter(value);
    setCurrentPage(1);
    setLoading(true);
    setFeedback("");
  };

  const resetFilters = () => {
    setSearch("");
    setDebouncedSearch("");
    setCategoryFilter("All");
    setTypeFilter("All");
    setStartDate("");
    setEndDate("");
    setCurrentPage(1);
    setLoading(true);
    setFeedback("");
  };

  const handleResetActivityLog = async () => {
    if (!window.confirm(
      "Are you sure you want to reset the Activity Log? This will permanently delete all activity records."
    )) {
      return;
    }

    setResetting(true);
    setError("");
    setFeedback("");
    try {
      await resetActivityLogs();
      setActivities([]);
      setTotalRecords(0);
      setMatchingRecords(0);
      setTotalPages(1);
      setCurrentPage(1);
      setLoading(true);
      setFeedback("Activity Log reset successfully.");
      setRefreshKey(key => key + 1);
    } catch (requestError) {
      setError(requestError.message || "Unable to reset Activity Log records.");
    } finally {
      setResetting(false);
    }
  };

  const handleCategoryChange = value => {
    setCategoryFilter(value);
    setTypeFilter("All");
    setCurrentPage(1);
    setLoading(true);
    setFeedback("");
  };

  const openDetails = async activity => {
    setSelectedActivity(activity);
    setDetailsLoading(true);
    setDetailsError("");
    try {
      const details = await getActivityLog(activity.id);
      setSelectedActivity(details);
    } catch (requestError) {
      setDetailsError(requestError.message || "Unable to load activity details.");
    } finally {
      setDetailsLoading(false);
    }
  };

  const exportCSV = async () => {
    setFeedback("");
    try {
      const records = await exportActivityLogs({
        ...requestFilters,
        search: search.trim()
      });
      const headers = ["S.No.", "Date & Time", "Activity", "Description"];
      const rows = records.map((activity, index) => [
        index + 1,
        formatDateTime(
          activity.createdAt
        ),
        activity.activity,
        formatDatesInText(activity.description, filters.timezone)
      ]);
      const csv = [headers, ...rows]
        .map(row => row.map(escapeCSV).join(","))
        .join("\r\n");
      const blob = new Blob(["\uFEFF", csv], {
        type: "text/csv;charset=utf-8;"
      });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `activity_log_${getFilenameDate(DISPLAY_TIME_ZONE)}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setFeedback(`${records.length} matching records exported to CSV.`);
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to export Activity Log records.");
    }
  };

  return (
    <div className="activity-log-page">
      <div className="activity-log-header">
        <div>
          <h1>Activity Log</h1>
          <p>Review important actions and events recorded in the system.</p>
        </div>
        <div className="activity-log-header-actions">
          <button
            className="activity-log-button activity-log-export-button"
            disabled={loading || matchingRecords === 0}
            type="button"
            onClick={exportCSV}
          >
            <Download size={17} />
            Export CSV
          </button>
        </div>
      </div>

      {feedback && (
        <div className="activity-log-feedback" role="status">
          {feedback}
          <button
            aria-label="Dismiss message"
            type="button"
            onClick={() => setFeedback("")}
          >
            <X size={15} />
          </button>
        </div>
      )}

      {error && (
        <div className="activity-log-error" role="alert">
          {error}
        </div>
      )}

      <div className="activity-log-summary">
        <div className="activity-log-summary-icon">
          <Activity size={21} />
        </div>
        <div>
          <span>Total Activities</span>
          <strong>{totalRecords.toLocaleString("en-US")}</strong>
        </div>
        <div className="activity-log-summary-meta">
          <span>{matchingRecords.toLocaleString("en-US")} matching current filters</span>
        </div>
      </div>

      <section className="activity-log-card">
        <div className="activity-log-card-heading">
          <div>
            <h2>All Activities</h2>
            <p>
              Latest activity appears first.               Times are shown in {DISPLAY_TIME_ZONE}.
            </p>
          </div>
          <span className="activity-log-record-count">
            {matchingRecords.toLocaleString("en-US")} records
          </span>
        </div>

        <div className="activity-log-toolbar">
          <label className="activity-log-search">
            <Search size={18} />
            <input
              aria-label="Search activities"
              placeholder="Search employee, item, activity, or description..."
              type="search"
              value={search}
              onChange={event => updateFilter(setSearch)(event.target.value)}
            />
          </label>

          <label className="activity-log-filter">
            <Filter size={16} />
            <select
              aria-label="Filter by category"
              value={categoryFilter}
              onChange={event => handleCategoryChange(event.target.value)}
              disabled={filtersLoading}
            >
              <option value="All">All categories</option>
              {filters.categories.map(category => (
                <option key={category} value={category}>{category}</option>
              ))}
            </select>
          </label>

          <label className="activity-log-filter">
            <select
              aria-label="Filter by activity type"
              value={typeFilter}
              onChange={event => updateFilter(setTypeFilter)(event.target.value)}
              disabled={filtersLoading}
            >
              <option value="All">All activity types</option>
              {filters.actions.map(action => (
                <option key={action} value={action}>{action}</option>
              ))}
            </select>
          </label>

          <label className="activity-log-date-filter">
            <CalendarDays size={16} />
            <span>From</span>
            <input
              aria-label="Filter from date"
              type="date"
              value={startDate}
              max={endDate || undefined}
              onChange={event => updateFilter(setStartDate)(event.target.value)}
            />
          </label>

          <label className="activity-log-date-filter">
            <span>To</span>
            <input
              aria-label="Filter to date"
              type="date"
              value={endDate}
              min={startDate || undefined}
              onChange={event => updateFilter(setEndDate)(event.target.value)}
            />
          </label>

          <button
            className="activity-log-reset-button"
            title="Reset Activity Log"
            type="button"
            onClick={handleResetActivityLog}
            disabled={loading || resetting}
          >
            <RefreshCw size={16} />
            {resetting ? "Resetting..." : "Reset"}
          </button>
        </div>

        <div className="activity-log-table-scroll">
          <table className="activity-log-table">
            <thead>
              <tr>
                <th scope="col">S.No.</th>
                <th scope="col">Date &amp; Time</th>
                <th scope="col">Activity</th>
                <th scope="col">Description</th>
                <th scope="col">Action</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr>
                  <td className="activity-log-empty-cell" colSpan="5">
                    Loading activity records...
                  </td>
                </tr>
              ) : activities.length > 0 ? activities.map((activity, index) => {
                const Icon = CATEGORY_ICONS[activity.category] || Bell;
                const categoryClass = getCategoryClass(activity.category);
                const notificationStatus = String(
                  activity.notificationStatus || ""
                ).toLowerCase();
                const failed = notificationStatus === "failed";

                return (
                  <tr key={activity.id}>
                    <td className="activity-log-serial">
                      {(currentPage - 1) * PAGE_SIZE + index + 1}
                    </td>
                    <td className="activity-log-date-cell">
                      <span>
                        {formatDateTime(
                          activity.createdAt
                        )}
                      </span>
                    </td>
                    <td>
                      <div className="activity-log-event-cell">
                        <span className={`activity-log-category-icon activity-log-category-${categoryClass}`}>
                          <Icon size={16} />
                        </span>
                        <span className="activity-log-event-copy">
                          <span className={`activity-log-event-name activity-log-event-${failed ? "failed" : categoryClass}`}>
                            {activity.activity}
                          </span>
                          <span className="activity-log-category-label">{activity.category}</span>
                          {notificationStatus && (
                            <span
                              className={`activity-log-notification-status activity-log-notification-status-${notificationStatus}`}
                            >
                              {formatNotificationStatus(activity.notificationStatus)}
                            </span>
                          )}
                        </span>
                      </div>
                    </td>
                    <td className="activity-log-description-cell">
                      {formatDatesInText(activity.description, filters.timezone)}
                    </td>
                    <td>
                      <button
                        className="activity-log-view-button"
                        type="button"
                        onClick={() => openDetails(activity)}
                      >
                        <Eye size={15} />
                        View
                      </button>
                    </td>
                  </tr>
                );
              }) : (
                <tr>
                  <td className="activity-log-empty-cell" colSpan="5">
                    <div className="activity-log-empty">
                      <div className="activity-log-empty-icon">
                        <Search size={25} />
                      </div>
                      <strong>
                        {totalRecords === 0
                          ? "No activity records available"
                          : "No activities found"}
                      </strong>
                      <span>
                        {totalRecords === 0
                          ? "There are no Activity Log records to display."
                          : "Try changing your search terms or filters."}
                      </span>
                      <button type="button" onClick={resetFilters}>Reset filters</button>
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="activity-log-pagination">
          <span>
            {matchingRecords === 0
              ? "Showing 0 records"
              : `Showing ${(currentPage - 1) * PAGE_SIZE + 1}–${Math.min(currentPage * PAGE_SIZE, matchingRecords)} of ${matchingRecords}`}
          </span>
          <div className="activity-log-pagination-controls">
            <button
              aria-label="Previous page"
              disabled={currentPage <= 1 || loading}
              type="button"
              onClick={() => {
                setLoading(true);
                setCurrentPage(page => Math.max(1, page - 1));
              }}
            >
              <ChevronLeft size={17} />
              Previous
            </button>
            <span>Page {currentPage} of {totalPages}</span>
            <button
              aria-label="Next page"
              disabled={currentPage >= totalPages || loading}
              type="button"
              onClick={() => {
                setLoading(true);
                setCurrentPage(page => Math.min(totalPages, page + 1));
              }}
            >
              Next
              <ChevronRight size={17} />
            </button>
          </div>
        </div>
      </section>

      {selectedActivity && (
        <ActivityDetailsModal
          activity={selectedActivity}
          loading={detailsLoading}
          error={detailsError}
          timeZone={filters.timezone}
          onClose={() => setSelectedActivity(null)}
        />
      )}
    </div>
  );
}

function ActivityDetailsModal({
  activity,
  loading,
  error,
  timeZone,
  onClose
}) {
  const Icon = CATEGORY_ICONS[activity.category] || Bell;
  const fields = [
    { label: "Activity ID", value: activity.id },
    { label: "Activity type", value: activity.activity },
    {
      label: "Date and time",
      value: formatDateTime(activity.createdAt)
    },
    { label: "Performed by", value: activity.user },
    { label: "Description", value: formatDatesInText(activity.description, timeZone), wide: true },
    { label: "Related employee", value: activity.employeeName },
    { label: "Employee email", value: activity.employeeEmail },
    { label: "Item ID", value: activity.itemId },
    { label: "Related item", value: activity.itemName },
    { label: "Recipient name", value: activity.recipientName },
    { label: "Recipient email", value: activity.recipientEmail },
    { label: "Notification channel", value: activity.channel },
    {
      label: "Notification status",
      value: formatNotificationStatus(activity.notificationStatus)
    },
    { label: "Failure reason", value: activity.failureReason, wide: true }
  ].filter(field => field.value !== null && field.value !== undefined && field.value !== "");

  return (
    <div
      className="activity-log-modal-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        aria-labelledby="activity-details-title"
        aria-modal="true"
        className="activity-log-details-modal"
        role="dialog"
      >
        <header className="activity-log-modal-header">
          <div className="activity-log-modal-heading">
            <span className={`activity-log-category-icon activity-log-category-${getCategoryClass(activity.category)}`}>
              <Icon size={18} />
            </span>
            <div>
              <span className="activity-log-modal-eyebrow">{activity.category} activity</span>
              <h2 id="activity-details-title">{activity.activity}</h2>
            </div>
          </div>
          <button
            aria-label="Close activity details"
            className="activity-log-modal-close"
            type="button"
            onClick={onClose}
          >
            <X size={19} />
          </button>
        </header>

        {loading && <p className="activity-log-details-state">Loading activity details...</p>}
        {error && <p className="activity-log-error" role="alert">{error}</p>}

        {!loading && !error && (
          <dl className="activity-log-detail-grid">
            {fields.map(field => (
              <div
                className={field.wide ? "activity-log-detail-wide" : ""}
                key={field.label}
              >
                <dt>{field.label}</dt>
                <dd>{field.value}</dd>
              </div>
            ))}
            {activity.details && Object.keys(activity.details).length > 0 && (
              <div className="activity-log-detail-wide">
                <dt>Additional details</dt>
                <dd><pre>{JSON.stringify(formatActivityDetails(activity.details, timeZone), null, 2)}</pre></dd>
              </div>
            )}
            {activity.attempts?.length > 0 && (
              <div className="activity-log-detail-wide">
                <dt>Delivery attempts</dt>
                <dd>
                  <ul>
                    {activity.attempts.map(attempt => (
                      <li key={attempt.attempt_number}>
                        Attempt {attempt.attempt_number}: {attempt.status}
                        {attempt.attempted_at_ms != null
                          ? ` at ${formatDateTime(attempt.attempted_at_ms)}`
                          : ""}
                        {attempt.failure_reason ? ` — ${attempt.failure_reason}` : ""}
                      </li>
                    ))}
                  </ul>
                </dd>
              </div>
            )}
          </dl>
        )}

        <footer className="activity-log-modal-footer">
          <button className="activity-log-cancel-button" type="button" onClick={onClose}>
            Close
          </button>
        </footer>
      </section>
    </div>
  );
}

export default ActivityLog;
