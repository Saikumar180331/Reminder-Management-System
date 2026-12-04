import { useEffect, useMemo, useState } from "react";
import { format } from "date-fns";
import { CalendarDays } from "lucide-react";
import CalendarEventDetails from "./CalendarEventDetails";
import CalendarGrid from "./CalendarGrid";
import CalendarToolbar from "./CalendarToolbar";
import UpcomingDeadlines from "./UpcomingDeadlines";
import {
  getCalendarToday,
  getItemExpiryDate,
  getItemStatus,
  getMonthDays
} from "../../utils/calendarUtils";
import {
  getCalendarEmployees,
  getCalendarEvents,
  getCalendarFilters,
  getCalendarUpcoming,
  getCalendarSettings
} from "../../services/calendarService";
import "../../styles/calendar.css";

function filterCalendarEvents(items, employeeFilter, categoryFilter, search) {
  const normalizedSearch = search.trim().toLowerCase();

  return items.filter(item => {
    const matchesEmployee =
      employeeFilter === "All"
      || String(item.employee_id) === employeeFilter;
    const matchesCategory =
      categoryFilter === "All" || item.category === categoryFilter;
    const matchesSearch = !normalizedSearch || [
      item.item_id,
      item.item_name,
      item.employee_name,
      item.category
    ].some(value => String(value || "").toLowerCase().includes(normalizedSearch));

    return matchesEmployee && matchesCategory && matchesSearch;
  });
}

function Calendar() {
  const [currentMonth, setCurrentMonth] = useState(() => new Date());
  const [employeeFilter, setEmployeeFilter] = useState("All");
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [search, setSearch] = useState("");
  const [selectedItem, setSelectedItem] = useState(null);
  const [settings, setSettings] = useState(null);
  const [employees, setEmployees] = useState([]);
  const [categories, setCategories] = useState([]);
  const [events, setEvents] = useState([]);
  const [upcomingEvents, setUpcomingEvents] = useState([]);
  const [metadataLoading, setMetadataLoading] = useState(true);
  const [eventsLoading, setEventsLoading] = useState(false);
  const [metadataError, setMetadataError] = useState("");
  const [eventsError, setEventsError] = useState("");

  useEffect(() => {
    let active = true;

    const loadMetadata = async () => {
      setMetadataLoading(true);
      setMetadataError("");
      try {
        const calendarSettings = await getCalendarSettings();
        const [calendarCategories, employeeOptions, upcoming] = await Promise.all([
          getCalendarFilters(),
          getCalendarEmployees(),
          getCalendarUpcoming(format(
            getCalendarToday(calendarSettings.timezone),
            "yyyy-MM-dd"
          ))
        ]);
        if (!active) {
          return;
        }
        setSettings(calendarSettings);
        setCategories(calendarCategories);
        setEmployees(employeeOptions);
        setUpcomingEvents(upcoming);
        setCurrentMonth(getCalendarToday(calendarSettings.timezone));
      } catch (error) {
        if (active) {
          setMetadataError(error instanceof Error
            ? error.message
            : "Unable to load Calendar settings and filters.");
        }
      } finally {
        if (active) {
          setMetadataLoading(false);
        }
      }
    };

    loadMetadata();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!settings || metadataLoading) {
      return undefined;
    }

    let active = true;
    const days = getMonthDays(currentMonth, settings.weekStartsOn);
    const startDate = format(days[0], "yyyy-MM-dd");
    const endDate = format(days[days.length - 1], "yyyy-MM-dd");

    const loadEvents = async () => {
      setEventsLoading(true);
      setEventsError("");
      try {
        const result = await getCalendarEvents(startDate, endDate);
        if (active) {
          setEvents(result);
        }
      } catch (error) {
        if (active) {
          setEvents([]);
          setEventsError(error instanceof Error
            ? error.message
            : "Unable to load calendar events.");
        }
      } finally {
        if (active) {
          setEventsLoading(false);
        }
      }
    };

    loadEvents();
    return () => {
      active = false;
    };
  }, [currentMonth, metadataLoading, settings]);

  const datedEvents = useMemo(() => events
    .map(item => {
      const expiryDate = getItemExpiryDate(item.expiry_date);
      if (!expiryDate) {
        return null;
      }
      return {
        ...item,
        expiryDate,
        status: getItemStatus(item.expiry_date, settings.timezone)
      };
    })
    .filter(Boolean), [events, settings]);

  const datedUpcomingEvents = useMemo(() => upcomingEvents
    .map(item => {
      const expiryDate = getItemExpiryDate(item.expiry_date);
      if (!expiryDate) {
        return null;
      }
      return {
        ...item,
        expiryDate,
        status: getItemStatus(item.expiry_date, settings.timezone)
      };
    })
    .filter(Boolean), [upcomingEvents, settings]);

  const filteredEvents = useMemo(
    () => filterCalendarEvents(datedEvents, employeeFilter, categoryFilter, search),
    [datedEvents, employeeFilter, categoryFilter, search]
  );
  const filteredUpcomingEvents = useMemo(
    () => filterCalendarEvents(
      datedUpcomingEvents,
      employeeFilter,
      categoryFilter,
      search
    ),
    [datedUpcomingEvents, employeeFilter, categoryFilter, search]
  );

  const today = settings
    ? getCalendarToday(settings.timezone)
    : new Date();

  return (
    <main className="calendar-page">
      <header className="calendar-page-header">
        <div className="calendar-page-title">
          <span className="calendar-page-icon" aria-hidden="true">
            <CalendarDays size={23} />
          </span>
          <div>
            <h1>Calendar</h1>
            <p>View item expiry dates and upcoming deadlines.</p>
          </div>
        </div>
      </header>

      {(metadataError || eventsError) && (
        <div className="calendar-error" role="alert">
          {metadataError || eventsError}
        </div>
      )}

      {metadataLoading && (
        <div className="calendar-loading" role="status" aria-live="polite">
          Loading Calendar settings and filters...
        </div>
      )}

      <CalendarToolbar
        currentMonth={currentMonth}
        employees={employees}
        categories={categories}
        employeeFilter={employeeFilter}
        categoryFilter={categoryFilter}
        search={search}
        today={today}
        onMonthChange={setCurrentMonth}
        onEmployeeChange={setEmployeeFilter}
        onCategoryChange={setCategoryFilter}
        onSearchChange={setSearch}
      />

      {eventsLoading && (
        <div className="calendar-loading" role="status" aria-live="polite">
          Loading calendar events...
        </div>
      )}

      {!metadataLoading && !metadataError && !eventsLoading && !eventsError && !filteredEvents.length && (
        <div className="calendar-empty" role="status">
          No item expiry events match this date range and these filters.
        </div>
      )}

      <div className="calendar-content">
        <CalendarGrid
          currentMonth={currentMonth}
          events={filteredEvents}
          timeZone={settings?.timezone}
          today={today}
          weekStartsOn={settings?.weekStartsOn}
          onEventClick={setSelectedItem}
        />
        <UpcomingDeadlines
          events={filteredUpcomingEvents}
          today={today}
          timeZone={settings?.timezone}
          onEventClick={setSelectedItem}
        />
      </div>

      {selectedItem && (
        <CalendarEventDetails
          item={selectedItem}
          timeZone={settings?.timezone}
          onClose={() => setSelectedItem(null)}
        />
      )}
    </main>
  );
}

export default Calendar;