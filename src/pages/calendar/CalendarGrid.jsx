import { format, isSameDay, isSameMonth } from "date-fns";
import { getMonthDays } from "../../utils/calendarUtils";
import CalendarEvent from "./CalendarEvent";

function CalendarGrid({
  currentMonth,
  events,
  today,
  timeZone,
  weekStartsOn,
  onEventClick
}) {
  const days = getMonthDays(currentMonth, weekStartsOn);
  const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  const firstDay = weekStartsOn === "Monday" ? 1 : 0;
  const orderedWeekdays = [
    ...weekdays.slice(firstDay),
    ...weekdays.slice(0, firstDay)
  ];

  return (
    <section className="calendar-grid-card" aria-label="Monthly calendar">
      <div className="calendar-weekdays" aria-hidden="true">
        {orderedWeekdays.map(day => (
          <div className="calendar-weekday" key={day}>{day}</div>
        ))}
      </div>

      <div className="calendar-days-grid">
        {days.map(day => {
          const dayEvents = events.filter(event =>
            isSameDay(event.expiryDate, day)
          );
          const outsideMonth = !isSameMonth(day, currentMonth);

          return (
            <div
              className={[
                "calendar-day",
                outsideMonth ? "calendar-day-outside" : "",
                isSameDay(day, today) ? "calendar-day-today" : ""
              ].filter(Boolean).join(" ")}
              key={format(day, "yyyy-MM-dd")}
            >
              <span className="calendar-day-number">
                {format(day, "d")}
                {isSameDay(day, today) && (
                  <span className="calendar-today-label">Today</span>
                )}
              </span>
              <div className="calendar-day-events">
                {dayEvents.map((event, index) => (
                  <CalendarEvent
                    key={event.id || event.item_id || `${event.item_name}-${index}`}
                    item={event}
                    timeZone={timeZone}
                    onClick={() => onEventClick(event)}
                  />
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

export default CalendarGrid;