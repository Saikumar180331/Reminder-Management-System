import { useNavigate } from "react-router-dom";
import { Pencil, X } from "lucide-react";
import { formatCalendarDateTime } from "../../utils/calendarUtils";

function CalendarEventDetails({ item, timeZone, onClose }) {
  const navigate = useNavigate();

  const openItem = path => {
    onClose();
    navigate(path);
  };

  return (
    <div
      className="calendar-modal-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        aria-labelledby="calendar-event-title"
        aria-modal="true"
        className="calendar-event-modal"
        role="dialog"
      >
        <div className="calendar-modal-header">
          <div>
            <span className={`calendar-status-badge calendar-status-${item.status.toLowerCase().replace(/\s+/g, "-")}`}>
              {item.status}
            </span>
            <h2 id="calendar-event-title">{item.item_name || "Item details"}</h2>
          </div>
          <button
            aria-label="Close event details"
            className="calendar-icon-button"
            type="button"
            onClick={onClose}
          >
            <X size={19} />
          </button>
        </div>

        <dl className="calendar-item-details">
          <div>
            <dt>Item ID</dt>
            <dd>{item.item_id || "-"}</dd>
          </div>
          <div>
            <dt>Category</dt>
            <dd>{item.category || "-"}</dd>
          </div>
          <div>
            <dt>Assigned employee</dt>
            <dd>{item.employee_name || "Unassigned"}</dd>
          </div>
          <div>
            <dt>Employee email</dt>
            <dd>{item.employee_email || "-"}</dd>
          </div>
          <div>
            <dt>Employee phone</dt>
            <dd>{item.employee_phone || "-"}</dd>
          </div>
          <div>
            <dt>Issue date</dt>
            <dd>{formatCalendarDateTime(item.issue_date, timeZone)}</dd>
          </div>
          <div>
            <dt>Expiry date</dt>
            <dd>{formatCalendarDateTime(item.expiry_date, timeZone)}</dd>
          </div>
        </dl>

        <div className="calendar-modal-actions">
          {item.id && (
            <>
              <button
                className="calendar-secondary-button"
                type="button"
                onClick={() => openItem(`/items/view/${encodeURIComponent(item.id)}`)}
              >
                View item
              </button>
              <button
                className="calendar-primary-button"
                type="button"
                onClick={() => openItem(`/items/edit/${encodeURIComponent(item.id)}`)}
              >
                <Pencil size={15} />
                Edit item
              </button>
            </>
          )}
        </div>
      </section>
    </div>
  );
}

export default CalendarEventDetails;