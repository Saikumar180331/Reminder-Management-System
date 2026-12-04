import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Search, X } from "lucide-react";
import {
  getReminderLog,
  getReminderLogFilters,
  getReminderLogs
} from "../../services/reminderLogService";
import { formatDisplayDateTime } from "../../utils/dateUtils";
import "../../styles/scheduler.css";

const PAGE_SIZE = 20;
const STATUS_LABELS = {
  scheduled: "Scheduled",
  pending: "Pending",
  sent: "Sent",
  delivered: "Delivered",
  failed: "Failed",
  retrying: "Retrying"
};

function formatStatus(record) {
  return STATUS_LABELS[record.status] || "Unknown";
}

function statusClass(status) {
  if (status === "failed") {
    return "scheduler-badge-danger";
  }
  if (status === "sent" || status === "delivered") {
    return "scheduler-badge-success";
  }
  if (status === "pending" || status === "scheduled" || status === "retrying") {
    return "scheduler-badge-info";
  }
  return "scheduler-badge-muted";
}

function ReminderLog() {
  const [records, setRecords] = useState([]);
  const [filterOptions, setFilterOptions] = useState({ statuses: [], channels: [] });
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [status, setStatus] = useState("");
  const [channel, setChannel] = useState("");
  const [reminderFrom, setReminderFrom] = useState("");
  const [reminderTo, setReminderTo] = useState("");
  const [expiryFrom, setExpiryFrom] = useState("");
  const [expiryTo, setExpiryTo] = useState("");
  const [page, setPage] = useState(1);
  const [pageInfo, setPageInfo] = useState({ total: 0, totalPages: 1 });
  const [loading, setLoading] = useState(true);
  const [filtersLoading, setFiltersLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedRecord, setSelectedRecord] = useState(null);
  const [detailsLoading, setDetailsLoading] = useState(false);
  const [detailsError, setDetailsError] = useState("");
  const listRequest = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(search.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    getReminderLogFilters()
      .then(options => setFilterOptions({
        ...options,
        statuses: options.statuses.filter(option => option !== "skipped")
      }))
      .catch(requestError => {
        setError(requestError.message || "Unable to load Reminder Log filters.");
      })
      .finally(() => setFiltersLoading(false));
  }, []);

  useEffect(() => {
    const requestId = listRequest.current + 1;
    listRequest.current = requestId;
    getReminderLogs({
      search: debouncedSearch,
      status,
      channel,
      reminder_date_from: reminderFrom,
      reminder_date_to: reminderTo,
      expiry_date_from: expiryFrom,
      expiry_date_to: expiryTo,
      page,
      page_size: PAGE_SIZE,
      exclude_skipped: true
    })
      .then(result => {
        if (listRequest.current !== requestId) {
          return;
        }
        setRecords(result.records.filter(record => record.status !== "skipped"));
        setPageInfo({ total: result.total, totalPages: result.totalPages });
        setError("");
      })
      .catch(requestError => {
        if (listRequest.current === requestId) {
          setError(requestError.message || "Unable to load Reminder Log records.");
          setRecords([]);
          setPageInfo({ total: 0, totalPages: 1 });
        }
      })
      .finally(() => {
        if (listRequest.current === requestId) {
          setLoading(false);
        }
      });
  }, [
    debouncedSearch,
    status,
    channel,
    reminderFrom,
    reminderTo,
    expiryFrom,
    expiryTo,
    page
  ]);

  const updateFilter = setter => value => {
    setter(value);
    setPage(1);
    setLoading(true);
  };

  const clearFilters = () => {
    setSearch("");
    setDebouncedSearch("");
    setStatus("");
    setChannel("");
    setReminderFrom("");
    setReminderTo("");
    setExpiryFrom("");
    setExpiryTo("");
    setPage(1);
    setLoading(true);
  };

  const openDetails = async record => {
    setSelectedRecord(record);
    setDetailsLoading(true);
    setDetailsError("");
    try {
      setSelectedRecord(await getReminderLog(record.id));
    } catch (requestError) {
      setDetailsError(requestError.message || "Unable to load reminder details.");
    } finally {
      setDetailsLoading(false);
    }
  };

  const closeDetails = () => {
    setSelectedRecord(null);
    setDetailsError("");
  };

  return (
    <main className="scheduler-app scheduler-reminder-log-page">
      <header className="scheduler-header">
        <div>
          <span className="scheduler-eyebrow">Database records</span>
          <h1>Reminder Log</h1>
          <p>Review reminder processing records and delivery attempts.</p>
        </div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler">
          Open Scheduler
        </Link>
      </header>

      <section className="scheduler-panel">
        <div className="scheduler-filters reminder-log-filters">
          <label className="scheduler-search">
            <Search size={17} />
            <input
              aria-label="Search reminders"
              placeholder="Search item, employee, or reminder ID"
              type="search"
              value={search}
              onChange={event => updateFilter(setSearch)(event.target.value)}
            />
          </label>
          <label className="scheduler-filter-select">
            <select
              aria-label="Filter by reminder status"
              disabled={filtersLoading}
              value={status}
              onChange={event => updateFilter(setStatus)(event.target.value)}
            >
              <option value="">All statuses</option>
              {filterOptions.statuses.map(option => (
                <option key={option} value={option}>{option}</option>
              ))}
            </select>
          </label>
          <label className="scheduler-filter-select">
            <select
              aria-label="Filter by channel"
              disabled={filtersLoading}
              value={channel}
              onChange={event => updateFilter(setChannel)(event.target.value)}
            >
              <option value="">All channels</option>
              {filterOptions.channels.map(option => (
                <option key={option} value={option}>{option.toUpperCase()}</option>
              ))}
            </select>
          </label>
          <label className="scheduler-date-filter">
            <span>Reminder from</span>
            <input
              aria-label="Reminder date from"
              max={reminderTo || undefined}
              type="date"
              value={reminderFrom}
              onChange={event => updateFilter(setReminderFrom)(event.target.value)}
            />
          </label>
          <label className="scheduler-date-filter">
            <span>Reminder to</span>
            <input
              aria-label="Reminder date to"
              min={reminderFrom || undefined}
              type="date"
              value={reminderTo}
              onChange={event => updateFilter(setReminderTo)(event.target.value)}
            />
          </label>
          <label className="scheduler-date-filter">
            <span>Expiry from</span>
            <input
              aria-label="Expiry date from"
              max={expiryTo || undefined}
              type="date"
              value={expiryFrom}
              onChange={event => updateFilter(setExpiryFrom)(event.target.value)}
            />
          </label>
          <label className="scheduler-date-filter">
            <span>Expiry to</span>
            <input
              aria-label="Expiry date to"
              min={expiryFrom || undefined}
              type="date"
              value={expiryTo}
              onChange={event => updateFilter(setExpiryTo)(event.target.value)}
            />
          </label>
          <button
            className="scheduler-button scheduler-button-secondary"
            type="button"
            onClick={clearFilters}
          >
            Clear filters
          </button>
        </div>

        {error && <div className="scheduler-alert" role="alert">{error}</div>}
        <div className="scheduler-table-scroll">
          <table className="scheduler-table">
            <thead>
              <tr>
                <th>Reminder ID</th>
                <th>Item</th>
                <th>Employee</th>
                <th>Expiry Date &amp; Time</th>
                <th>Rule</th>
                <th>Processing Date &amp; Time</th>
                <th>Channel</th>
                <th>Status</th>
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td className="scheduler-empty-cell" colSpan="9">Loading reminder records...</td></tr>
              ) : records.length ? records.map(record => (
                <tr key={record.id}>
                  <td>{record.id}</td>
                  <td>{record.item_name} <small>({record.item_id})</small></td>
                  <td>{record.employee_name || "-"}</td>
                  <td>{formatDisplayDateTime(record.expiry_date, "Unavailable")}</td>
                  <td>{record.rule_name}</td>
                  <td>{formatDisplayDateTime(`${record.scheduled_date}T${record.scheduled_time}`, "Unavailable", record.timezone_snapshot)}</td>
                  <td><span className="scheduler-channel-tag">{record.channel}</span></td>
                  <td>
                    <span className={`scheduler-badge ${statusClass(record.status)}`}>
                      {formatStatus(record)}
                    </span>
                  </td>
                  <td>
                    <button
                      className="scheduler-text-button"
                      type="button"
                      onClick={() => openDetails(record)}
                    >
                      View
                    </button>
                  </td>
                </tr>
              )) : (
                <tr><td className="scheduler-empty-cell" colSpan="9">
                  No reminder records match these filters.
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
        <footer className="scheduler-pagination">
          <span>{pageInfo.total} reminder records</span>
          <div>
            <button
              disabled={page <= 1 || loading}
              type="button"
              onClick={() => { setLoading(true); setPage(value => value - 1); }}
            >
              Previous
            </button>
            <span>Page {page} of {pageInfo.totalPages}</span>
            <button
              disabled={page >= pageInfo.totalPages || loading}
              type="button"
              onClick={() => { setLoading(true); setPage(value => value + 1); }}
            >
              Next
            </button>
          </div>
        </footer>
      </section>

      {selectedRecord && (
        <div className="reminder-log-backdrop" onClick={closeDetails}>
          <section
            aria-labelledby="reminder-log-details-title"
            aria-modal="true"
            className="reminder-log-details"
            onClick={event => event.stopPropagation()}
            role="dialog"
          >
            <header>
              <div>
                <h2 id="reminder-log-details-title">Reminder Details</h2>
                <p>Reminder #{selectedRecord.id}</p>
              </div>
              <button aria-label="Close reminder details" type="button" onClick={closeDetails}>
                <X size={20} />
              </button>
            </header>
            {detailsError && <div className="scheduler-alert" role="alert">{detailsError}</div>}
            {detailsLoading ? (
              <p role="status">Loading reminder details...</p>
            ) : (
              <>
                <dl>
                  <div><dt>Item</dt><dd>{selectedRecord.item_name} ({selectedRecord.item_id})</dd></div>
                  <div><dt>Employee</dt><dd>{selectedRecord.employee_name || "-"}</dd></div>
                  <div><dt>Expiry Date &amp; Time</dt><dd>{formatDisplayDateTime(selectedRecord.expiry_date, "Unavailable")}</dd></div>
                  <div><dt>Reminder Rule</dt><dd>{selectedRecord.rule_name}</dd></div>
                  <div><dt>Processing Date &amp; Time</dt><dd>{formatDisplayDateTime(`${selectedRecord.scheduled_date}T${selectedRecord.scheduled_time}`, "Unavailable", selectedRecord.timezone_snapshot)}</dd></div>
                  {selectedRecord.sent_at && (
                    <div><dt>Sent At</dt><dd>{formatDisplayDateTime(selectedRecord.sent_at, "Unavailable", selectedRecord.timezone_snapshot)}</dd></div>
                  )}
                  {selectedRecord.delivered_at && (
                    <div><dt>Delivered At</dt><dd>{formatDisplayDateTime(selectedRecord.delivered_at, "Unavailable", selectedRecord.timezone_snapshot)}</dd></div>
                  )}
                  <div><dt>Channel</dt><dd>{selectedRecord.channel}</dd></div>
                  <div><dt>Scheduler Run</dt><dd>{selectedRecord.scheduler_run_id || "Unavailable"}</dd></div>
                  <div><dt>Status</dt><dd>{formatStatus(selectedRecord)}</dd></div>
                  <div><dt>Timezone</dt><dd>{selectedRecord.timezone_snapshot}</dd></div>
                  {selectedRecord.error_message && (
                    <div className="reminder-log-detail-wide">
                      <dt>Processing / failure reason</dt>
                      <dd>{selectedRecord.error_message}</dd>
                    </div>
                  )}
                </dl>
                <h3>Channel Attempts</h3>
                {selectedRecord.attempts?.length ? (
                  <ul className="reminder-log-attempts">
                    {selectedRecord.attempts.map(attempt => (
                      <li key={attempt.id}>
                        <strong>Attempt {attempt.attempt_number}: {attempt.status}</strong>
                        <span>{formatDisplayDateTime(attempt.attempted_at, "Unavailable", selectedRecord.timezone_snapshot)}</span>
                        {attempt.reason && <p>{attempt.reason}</p>}
                        {attempt.provider_message_id && (
                          <p>Provider message ID: {attempt.provider_message_id}</p>
                        )}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="scheduler-muted">
                    No channel attempts were recorded for this delivery outcome.
                  </p>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </main>
  );
}

export default ReminderLog;
