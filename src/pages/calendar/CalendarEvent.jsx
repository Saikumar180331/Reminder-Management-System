import { formatCalendarDateTime } from "../../utils/calendarUtils";

function CalendarEvent({ item, timeZone, onClick }) {
  const statusClass = item.status.toLowerCase().replace(/\s+/g, "-");
  const dateTime = formatCalendarDateTime(item.expiry_date, timeZone);
  return (
    <button
      className={`calendar-event calendar-event-${statusClass}`}
      type="button"
      title={`${item.item_name} - ${dateTime} - ${item.status}`}
      onClick={onClick}
    >
      <span className="calendar-event-dot" aria-hidden="true" />
      <span className="calendar-event-name">{item.item_name || "Unnamed item"}</span>
      <span className="calendar-event-time">{dateTime}</span>
    </button>
  );
}

export default CalendarEvent;