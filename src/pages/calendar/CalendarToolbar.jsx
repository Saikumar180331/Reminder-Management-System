import { addMonths, format, subMonths } from "date-fns";
import { ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";

function CalendarToolbar({
  currentMonth,
  employees,
  categories,
  employeeFilter,
  categoryFilter,
  search,
  today,
  onMonthChange,
  onEmployeeChange,
  onCategoryChange,
  onSearchChange
}) {
  const goToToday = () => onMonthChange(today);

  return (
    <section className="calendar-toolbar" aria-label="Calendar controls">
      <div className="calendar-month-controls">
        <button
          className="calendar-icon-button"
          type="button"
          aria-label="Previous month"
          onClick={() => onMonthChange(month => subMonths(month, 1))}
        >
          <ChevronLeft size={19} />
        </button>
        <h2>{format(currentMonth, "MMMM yyyy")}</h2>
        <button
          className="calendar-icon-button"
          type="button"
          aria-label="Next month"
          onClick={() => onMonthChange(month => addMonths(month, 1))}
        >
          <ChevronRight size={19} />
        </button>
        <button className="calendar-today-button" type="button" onClick={goToToday}>
          <RotateCcw size={15} />
          Today
        </button>
      </div>

      <div className="calendar-filters">
        <input
          aria-label="Search calendar items"
          className="calendar-search"
          type="search"
          placeholder="Search items..."
          value={search}
          onChange={event => onSearchChange(event.target.value)}
        />
        <select
          aria-label="Filter by employee"
          value={employeeFilter}
          onChange={event => onEmployeeChange(event.target.value)}
        >
          <option value="All">All employees</option>
          {employees.map(employee => (
            <option key={employee.id} value={String(employee.id)}>
              {employee.name}
            </option>
          ))}
        </select>
        <select
          aria-label="Filter by category"
          value={categoryFilter}
          onChange={event => onCategoryChange(event.target.value)}
        >
          <option value="All">All categories</option>
          {categories.map(category => (
            <option key={category} value={category}>{category}</option>
          ))}
        </select>
      </div>
    </section>
  );
}

export default CalendarToolbar;