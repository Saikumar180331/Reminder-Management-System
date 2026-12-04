import { useEffect, useRef, useState } from "react";
import {
  getUpcomingReminders,
  SCHEDULER_UPDATED_EVENT
} from "../../../services/schedulerService";
import SchedulerFilters from "../components/SchedulerFilters";
import UpcomingRemindersTable from "../components/UpcomingRemindersTable";

const PAGE_SIZE = 10;

function UpcomingReminders() {
  const [records, setRecords] = useState([]);
  const [search, setSearch] = useState("");
  const [channel, setChannel] = useState("All");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [page, setPage] = useState(1);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const requestId = useRef(0);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const id = requestId.current + 1;
    requestId.current = id;
    getUpcomingReminders({
      search,
      channel,
      startDate,
      endDate,
      page,
      pageSize: PAGE_SIZE
    })
      .then(result => {
        if (requestId.current !== id) {
          return;
        }
        setRecords(result.records);
        setTotal(result.total);
        setTotalPages(result.totalPages);
        setError("");
      })
      .catch(requestError => {
        if (requestId.current === id) {
          setError(requestError.message || "Unable to load upcoming reminders.");
          setRecords([]);
          setTotal(0);
          setTotalPages(1);
        }
      })
      .finally(() => {
        if (requestId.current === id) {
          setLoading(false);
        }
      });
  }, [search, channel, startDate, endDate, page, refreshKey]);

  useEffect(() => {
    const refresh = () => {
      setLoading(true);
      setRefreshKey(value => value + 1);
    };
    window.addEventListener(SCHEDULER_UPDATED_EVENT, refresh);
    return () => window.removeEventListener(SCHEDULER_UPDATED_EVENT, refresh);
  }, []);

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div>
          <h2>Upcoming Reminders</h2>
          <p>Calculated from live Items, Recipients, and enabled reminder rules.</p>
        </div>
        <span className="scheduler-count-pill">{total} upcoming</span>
      </div>
      <p className="scheduler-simulation-note">
        These are calculated previews, not queued messages. Only the separate confirmed Scheduler action can send Slack; Email and SMS are never sent.
      </p>
      {error && <div className="scheduler-alert" role="alert">{error}</div>}
      <div className="scheduler-panel">
        <SchedulerFilters
          channel={channel}
          endDate={endDate}
          onChannelChange={value => { setChannel(value); setPage(1); setLoading(true); }}
          onEndDateChange={value => { setEndDate(value); setPage(1); setLoading(true); }}
          onSearchChange={value => { setSearch(value); setPage(1); setLoading(true); }}
          onStartDateChange={value => { setStartDate(value); setPage(1); setLoading(true); }}
          search={search}
          startDate={startDate}
        />
        {loading && <p role="status">Loading upcoming reminders...</p>}
        {!loading && <UpcomingRemindersTable reminders={records} />}
        <footer className="scheduler-pagination">
          <span>{total} upcoming reminders</span>
          <div>
            <button disabled={page <= 1 || loading} type="button" onClick={() => { setPage(value => value - 1); setLoading(true); }}>Previous</button>
            <span>Page {page} of {totalPages}</span>
            <button disabled={page >= totalPages || loading} type="button" onClick={() => { setPage(value => value + 1); setLoading(true); }}>Next</button>
          </div>
        </footer>
      </div>
    </section>
  );
}

export default UpcomingReminders;
