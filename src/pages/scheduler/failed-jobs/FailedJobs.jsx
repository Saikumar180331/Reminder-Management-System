import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getReminderLogs } from "../../../services/reminderLogService";
import FailedJobsTable from "../components/FailedJobsTable";
import SchedulerFilters from "../components/SchedulerFilters";

const PAGE_SIZE = 10;

function FailedJobs() {
  const navigate = useNavigate();
  const [jobs, setJobs] = useState([]);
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

  useEffect(() => {
    const id = requestId.current + 1;
    requestId.current = id;
    getReminderLogs({
      status: "failed",
      search,
      channel: channel === "All" ? "" : channel,
      reminder_date_from: startDate,
      reminder_date_to: endDate,
      page,
      page_size: PAGE_SIZE
    })
      .then(result => {
        if (requestId.current !== id) {
          return;
        }
        setJobs(result.records);
        setTotal(result.total);
        setTotalPages(result.totalPages);
        setError("");
      })
      .catch(requestError => {
        if (requestId.current === id) {
          setError(requestError.message || "Unable to load failed delivery records.");
          setJobs([]);
          setTotal(0);
          setTotalPages(1);
        }
      })
      .finally(() => {
        if (requestId.current === id) {
          setLoading(false);
        }
      });
  }, [search, channel, startDate, endDate, page]);

  const updateFilter = setter => value => {
    setter(value);
    setPage(1);
    setLoading(true);
  };

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div>
          <h2>Failed Delivery Records</h2>
          <p>Historical Reminder Log records marked failed. Retry is unavailable while delivery is disabled.</p>
        </div>
        <span className="scheduler-count-pill">{total} failed</span>
      </div>
      <p className="scheduler-simulation-note">
        Safe processing does not attempt delivery or create failed delivery records.
      </p>
      {error && <div className="scheduler-alert" role="alert">{error}</div>}
      <div className="scheduler-panel">
        <SchedulerFilters
          channel={channel}
          endDate={endDate}
          onChannelChange={updateFilter(setChannel)}
          onEndDateChange={updateFilter(setEndDate)}
          onSearchChange={updateFilter(setSearch)}
          onStartDateChange={updateFilter(setStartDate)}
          search={search}
          startDate={startDate}
        />
        {loading && <p role="status">Loading failed delivery records...</p>}
        {!loading && (
          <FailedJobsTable
            jobs={jobs}
            onView={job => navigate(`/scheduler/failed-jobs/${job.id}`)}
          />
        )}
        <footer className="scheduler-pagination">
          <span>{total} failed delivery records</span>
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

export default FailedJobs;
