
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Package, Pencil, CalendarDays, UserRound } from "lucide-react";
import { apiFetch } from "../../services/apiClient";
import { getCalendarSettings } from "../../services/calendarService";
import MarkAsRenewedModal from "./MarkAsRenewedModal";
import { getItemStatus } from "../../utils/calendarUtils";
import { formatDisplayDateTime } from "../../utils/dateUtils";
import "../../styles/items.css";

const ITEM_API = "/api/items";

function ItemDetails() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [item, setItem] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [renewalOpen, setRenewalOpen] = useState(false);
  const [renewalMessage, setRenewalMessage] = useState("");
  const [appTimezone, setAppTimezone] = useState("");
  const [timezoneError, setTimezoneError] = useState("");

  useEffect(() => {
    let active = true;
    getCalendarSettings()
      .then(settings => {
        if (active) setAppTimezone(settings.timezone);
      })
      .catch(settingsLoadError => {
        if (active) {
          setTimezoneError(settingsLoadError.message || "Unable to load application timezone.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;

    const loadItem = async () => {
      setLoading(true);
      setError("");

      try {
        const response = await apiFetch(`${ITEM_API}/${id}`);
        const result = await response.json();

        if (!response.ok) {
          throw new Error(result.message || "Unable to load item details.");
        }

        if (!active) {
          return;
        }

        setItem(result);
      } catch (loadError) {
        if (active) {
          setError(loadError instanceof Error
            ? loadError.message
            : "Unable to load item details.");
          setItem(null);
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    loadItem();
    return () => {
      active = false;
    };
  }, [id]);

  if (loading) {
    return <div className="item-loading">Loading item details...</div>;
  }

  if (!item) {
    return (
      <div className="item-not-found">
        <Package size={45} />
        <h2>{error === "Item not found." ? "Item Not Found" : "Unable to Load Item"}</h2>
        <p>{error || "The requested item could not be found."}</p>
        <button onClick={() => navigate("/items")}>
          Back to Items
        </button>
      </div>
    );
  }

  const status = getItemStatus(item.expiry_date, appTimezone);

  return (
    <div className="item-form-page">

      <div className="item-form-header">
        <div>
          <h1>Item Details</h1>
          <p>View complete information about this item.</p>
        </div>

        <button
          className="item-back-btn"
          onClick={() => navigate("/items")}
        >
          <ArrowLeft size={17} />
          Back to Items
        </button>
      </div>

      <div className="item-details-card">

        <div className="item-details-heading">
          <div className="item-details-icon">
            <Package size={28} />
          </div>

          <div>
            <h2>{item.item_name}</h2>
            <p>{item.item_id}</p>
          </div>

          <span className={`item-status ${status.toLowerCase().replace(/\s+/g, "-")}`}>
            {status}
          </span>
        </div>

        <div className="item-details-grid">

          <div className="item-detail">
            <span>Item ID</span>
            <strong>{item.item_id}</strong>
          </div>

          <div className="item-detail">
            <span>Item Name</span>
            <strong>{item.item_name}</strong>
          </div>

          <div className="item-detail">
            <span>Category</span>
            <strong>{item.category}</strong>
          </div>

          <div className="item-detail">
            <span>Company</span>
            <strong>{item.company_name || "-"}</strong>
          </div>

          {item.employee_name && (
            <div className="item-detail">
              <span>Assigned Employee</span>
              <strong>
                <UserRound size={16} />
                {item.employee_name}
              </strong>
            </div>
          )}

          <div className="item-detail">
            <span>Issue Date &amp; Time</span>
            <strong>
              <CalendarDays size={16} />
              {formatDisplayDateTime(item.issue_date, "-", appTimezone)}
            </strong>
          </div>

          <div className="item-detail">
            <span>Expiry Date &amp; Time</span>
            <strong>
              <CalendarDays size={16} />
              {formatDisplayDateTime(item.expiry_date, "-", appTimezone)}
            </strong>
          </div>

        </div>

        <div className="item-details-actions">
          {timezoneError && (
            <div className="item-error-message" role="alert">{timezoneError}</div>
          )}
          {renewalMessage && (
            <div className="csv-success-message" role="status">
              {renewalMessage}
            </div>
          )}
          <button
            className="item-renew-btn"
            onClick={() => setRenewalOpen(true)}
          >
            <CalendarDays size={17} />
            Mark as Renewed
          </button>
          <button
            className="item-edit-large-btn"
            onClick={() => navigate(`/items/edit/${item.id}`)}
          >
            <Pencil size={17} />
            Edit Item
          </button>
        </div>
      {renewalOpen && (
        <MarkAsRenewedModal
          item={item}
          onCancel={() => setRenewalOpen(false)}
          onConfirmed={(result) => {
            setItem(current => ({
              ...current,
              expiry_date: result.new_expiry_date,
            }));
            setRenewalMessage(
              `Certificate renewed. New expiry date: ${formatDisplayDateTime(result.new_expiry_date, "-", appTimezone)}.`,
            );
            setRenewalOpen(false);
          }}
        />
      )}

      </div>
    </div>
  );
}

export default ItemDetails;
