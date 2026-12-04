import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Calendar,
  CalendarDays,
  CheckCircle,
  Clock,
  Search,
  Timer,
  X
} from "lucide-react";
import {
  formatTimelineDate,
  getTimelineItemStatus
} from "../../utils/expiryTimelineUtils";
import "../../styles/expiry-timeline.css";

const CATEGORY_ICONS = {
  "six-months": CalendarDays,
  "five-months": CalendarDays,
  "four-months": CalendarDays,
  "three-months": Calendar,
  "two-months": Calendar,
  "one-month": Calendar,
  "fourteen-days": Timer,
  tomorrow: AlertTriangle,
  today: CheckCircle
};

function getStatusClass(status) {
  return status.toLowerCase().replace(/\s+/g, "-");
}

function ExpiryTimeline({ classification, employees }) {
  const [selectedCategoryId, setSelectedCategoryId] = useState("");
  const [search, setSearch] = useState("");

  const employeeById = useMemo(
    () => new Map(employees.map(employee => [String(employee.id), employee])),
    [employees]
  );
  const selectedCategory = classification.categories.find(
    category => category.id === selectedCategoryId
  );
  const selectedRecords = useMemo(() => {
    if (!selectedCategory) {
      return [];
    }

    return selectedCategory.items.map(item => {
      const employee = employeeById.get(String(item.employee_id));
      const employeeName = employee?.name || item.employee_name || "Unavailable";
      const employeeId = employee?.id ?? item.employee_id ?? "Unavailable";

      return {
        ...item,
        employeeName,
        employeeId,
        status: getTimelineItemStatus(item.remainingDays, item.categoryId)
      };
    });
  }, [selectedCategory, employeeById]);

  const filteredRecords = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) {
      return selectedRecords;
    }

    return selectedRecords.filter(item => [
      item.timelineItemId,
      item.item_id,
      item.item_name,
      item.category,
      item.employeeName,
      item.employeeId,
      item.status,
      item.priority
    ].some(value => String(value || "").toLowerCase().includes(query)));
  }, [search, selectedRecords]);

  useEffect(() => {
    if (!selectedCategoryId) {
      return undefined;
    }

    const handleKeyDown = event => {
      if (event.key === "Escape") {
        setSelectedCategoryId("");
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [selectedCategoryId]);

  const openCategory = categoryId => {
    setSearch("");
    setSelectedCategoryId(categoryId);
  };

  const summaryCards = [
    {
      title: "Total Upcoming Expirations",
      value: classification.summary.totalUpcomingExpirations,
      icon: CalendarDays,
      color: "blue"
    },
    {
      title: "Expiring Within 30 Days",
      value: classification.summary.expiringWithin30Days,
      icon: Clock,
      color: "orange"
    },
    {
      title: "Expiring Within 3 Months",
      value: classification.summary.expiringWithin3Months,
      icon: Calendar,
      color: "violet"
    },
    {
      title: "Expiring Today",
      value: classification.summary.expiringToday,
      icon: AlertTriangle,
      color: "red"
    }
  ];

  return (
    <section className="expiry-timeline" aria-labelledby="expiry-timeline-title">
      <div className="expiry-timeline-heading">
        <div>
          <h2 id="expiry-timeline-title">Expiry Timeline</h2>
          <p>Each eligible item is assigned to one exclusive expiry window.</p>
        </div>
        <span className="expiry-timeline-timezone">
          Dates use {classification.timeZone}
        </span>
      </div>

      <div className="expiry-timeline-summary">
        {summaryCards.map(summary => {
          const Icon = summary.icon;
          return (
            <article
              className={`expiry-timeline-summary-card expiry-timeline-summary-${summary.color}`}
              key={summary.title}
            >
              <span className="expiry-timeline-summary-icon"><Icon size={18} /></span>
              <div>
                <p>{summary.title}</p>
                <strong>{summary.value}</strong>
              </div>
            </article>
          );
        })}
      </div>

      <div className="expiry-timeline-card-grid">
        {classification.categories.map(category => {
          const Icon = CATEGORY_ICONS[category.id];
          return (
            <button
              aria-haspopup="dialog"
              className={`expiry-timeline-card expiry-timeline-card-${category.color}`}
              key={category.id}
              onClick={() => openCategory(category.id)}
              type="button"
            >
              <span className="expiry-timeline-card-icon"><Icon size={21} /></span>
              <span className="expiry-timeline-card-count">{category.count}</span>
              <span className="expiry-timeline-card-title">{category.title}</span>
              <span className="expiry-timeline-card-hint">View items</span>
            </button>
          );
        })}
      </div>

      {(classification.duplicateIds.length > 0 || classification.invalidItemIdCount > 0) && (
        <div className="expiry-timeline-warning" role="status">
          {classification.duplicateIds.length > 0 && (
            <span>
              Duplicate Item IDs were ignored: {classification.duplicateIds.join(", ")}.
            </span>
          )}
          {classification.invalidItemIdCount > 0 && (
            <span>
              {classification.invalidItemIdCount} item record(s) without a valid Item ID were excluded.
            </span>
          )}
        </div>
      )}
      {classification.invalidExpiryDateCount > 0 && (
        <div className="expiry-timeline-warning" role="status">
          {classification.invalidExpiryDateCount} item record(s) with invalid expiry dates were excluded.
        </div>
      )}

      {selectedCategory && (
        <div
          className="expiry-timeline-modal-backdrop"
          onClick={event => {
            if (event.target === event.currentTarget) {
              setSelectedCategoryId("");
            }
          }}
        >
          <section
            aria-labelledby="expiry-timeline-modal-title"
            aria-modal="true"
            className="expiry-timeline-modal"
            role="dialog"
          >
            <header className="expiry-timeline-modal-header">
              <div>
                <span className={`expiry-timeline-modal-indicator expiry-timeline-modal-${selectedCategory.color}`}>
                  {selectedCategory.count} {selectedCategory.count === 1 ? "item" : "items"}
                </span>
                <h2 id="expiry-timeline-modal-title">{selectedCategory.title}</h2>
                <p>Only items assigned to this exclusive expiry range are shown.</p>
              </div>
              <button
                aria-label="Close item details"
                className="expiry-timeline-close"
                onClick={() => setSelectedCategoryId("")}
                type="button"
              >
                <X size={20} />
              </button>
            </header>

            <label className="expiry-timeline-search">
              <Search size={17} />
              <input
                autoFocus
                onChange={event => setSearch(event.target.value)}
                placeholder="Search item, category, or employee"
                type="search"
                value={search}
              />
            </label>

            {filteredRecords.length > 0 ? (
              <div className="expiry-timeline-table-wrap">
                <table className="expiry-timeline-table">
                  <thead>
                    <tr>
                      <th>Item ID</th>
                      <th>Item Name</th>
                      <th>Category</th>
                      <th>Employee</th>
                      <th>Employee ID</th>
                      <th>Expiry Date &amp; Time</th>
                      <th>Remaining</th>
                      <th>Priority</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredRecords.map(item => (
                      <tr key={item.timelineItemId}>
                        <td>{item.item_id || item.id || item.timelineItemId}</td>
                        <td><strong>{item.item_name || "Unnamed item"}</strong></td>
                        <td>{item.category || "Uncategorized"}</td>
                        <td>{item.employeeName}</td>
                        <td>{item.employeeId}</td>
                        <td>{formatTimelineDate(item.expiry_date, classification.timeZone)}</td>
                        <td>{item.remainingDays} {item.remainingDays === 1 ? "day" : "days"}</td>
                        <td>
                          <span className={`expiry-timeline-badge expiry-priority-${item.priority.toLowerCase()}`}>
                            {item.priority}
                          </span>
                        </td>
                        <td>
                          <span className={`expiry-timeline-badge expiry-status-${getStatusClass(item.status)}`}>
                            {item.status}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="expiry-timeline-empty">
                <CalendarDays size={28} />
                <h3>{selectedRecords.length === 0 ? "No items in this period" : "No matching items"}</h3>
                <p>
                  {selectedRecords.length === 0
                    ? "Eligible items will appear here when their expiry dates enter this range."
                    : "Try a different search term."}
                </p>
              </div>
            )}

            <footer className="expiry-timeline-modal-footer">
              <span>{filteredRecords.length} of {selectedRecords.length} items</span>
              <button
                className="expiry-timeline-close-button"
                onClick={() => setSelectedCategoryId("")}
                type="button"
              >
                Close
              </button>
            </footer>
          </section>
        </div>
      )}
    </section>
  );
}

export default ExpiryTimeline;
