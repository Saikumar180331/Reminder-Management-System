import { useEffect, useRef, useState } from "react";
import {
  getSchedulerHistory,
  SCHEDULER_UPDATED_EVENT
} from "../../../services/schedulerService";
import ExecutionHistoryTable from "../components/ExecutionHistoryTable";
import SchedulerFilters from "../components/SchedulerFilters";

const PAGE_SIZE = 10;

function ExecutionHistory() {
  const [executions, setExecutions] = useState([]);
  const [search, setSearch] = useState("");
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
    getSchedulerHistory({
      search,
      startDate,
      endDate,
      page,
      pageSize: PAGE_SIZE
    })
      .then(result => {
        if (requestId.current !== id) {
          return;
        }
        setExecutions(result.records);
        setTotal(result.total);
        setTotalPages(result.totalPages);
        setError("");
      })
      .catch(requestError => {
        if (requestId.current === id) {
          setError(requestError.message || "Unable to load execution history.");
          setExecutions([]);
          setTotal(0);
          setTotalPages(1);
        }
      })
      .finally(() => {
        if (requestId.current === id) {
          setLoading(false);
        }
      });
  }, [search, startDate, endDate, page, refreshKey]);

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
          <h2>Execution History</h2>
          <p>Database records for manual safe-processing runs.</p>
        </div>
        <span className="scheduler-count-pill">{total} executions</span>
      </div>
      {error && <div className="scheduler-alert" role="alert">{error}</div>}
      <div className="scheduler-panel">
        <SchedulerFilters
          endDate={endDate}
          onEndDateChange={value => { setEndDate(value); setPage(1); setLoading(true); }}
          onSearchChange={value => { setSearch(value); setPage(1); setLoading(true); }}
          onStartDateChange={value => { setStartDate(value); setPage(1); setLoading(true); }}
          search={search}
          startDate={startDate}
        />
        {loading && <p role="status">Loading execution history...</p>}
        {!loading && <ExecutionHistoryTable executions={executions} />}
        <footer className="scheduler-pagination">
          <span>{total} executions</span>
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

export default ExecutionHistory;
