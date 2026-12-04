import { differenceInCalendarDays } from "date-fns";
import {
  formatCalendarDateTime,
} from "../../utils/calendarUtils";
import { getZonedDateTimeInputValue } from "../../utils/dateUtils";

function UpcomingDeadlines({ events, today, timeZone, onEventClick }) {
  const now = timeZone
    ? getZonedDateTimeInputValue(new Date(), timeZone)
    : "";
  const upcoming = events
    .filter(event => now && event.expiry_date >= now)
    .sort((a, b) => a.expiry_date.localeCompare(b.expiry_date))
    .slice(0, 8);

  return (
    <aside className="upcoming-deadlines">
      <div className="upcoming-deadlines-header">
        <div>
          <h2>Upcoming deadlines</h2>
          <p>Today and the next expiry dates</p>
        </div>
        <span className="upcoming-deadlines-count">{upcoming.length}</span>
      </div>

      {upcoming.length ? (
        <ul className="upcoming-deadlines-list">
          {upcoming.map((event, index) => {
            const daysRemaining = differenceInCalendarDays(event.expiryDate, today);
            const key = event.id || event.item_id || `${event.item_name}-${index}`;

            return (
              <li key={key}>
                <button
                  className="upcoming-deadline"
                  type="button"
                  onClick={() => onEventClick(event)}
                >
                  <span className={`upcoming-deadline-marker calendar-event-${event.status.toLowerCase().replace(/\s+/g, "-")}`} />
                  <span className="upcoming-deadline-content">
                    <strong>{event.item_name || "Unnamed item"}</strong>
                    <span>
                      {event.employee_name || "Unassigned"} · {formatCalendarDateTime(event.expiry_date, timeZone)}
                    </span>
                  </span>
                  <span className={`upcoming-deadline-when ${daysRemaining === 0 ? "is-due-today" : ""}`}>
                    {daysRemaining === 0 ? "Today" : daysRemaining === 1 ? "Tomorrow" : `${daysRemaining} days`}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="upcoming-deadlines-empty">
          No upcoming deadlines match these filters.
        </div>
      )}
    </aside>
  );
}

export default UpcomingDeadlines;