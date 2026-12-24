
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Save, Package } from "lucide-react";
import { apiFetch } from "../../services/apiClient";
import { getCalendarSettings } from "../../services/calendarService";
import { getRecipients } from "../../services/recipientApiService";
import { getDateTimeInputValue, normalizeDateTimeInput } from "../../utils/dateUtils";
import { ITEM_REMINDER_RULES, recipientLabel } from "./reminderOptions";
import "../../styles/items.css";

const categories = [
  "Certifications",
  "Contracts",
  "Licenses",
  "Documents",
  "Appointments",
  "Internal Deadlines",
  "Other"
];

const ITEM_API = "/api/items";
const EMPLOYEE_API = "/api/employees";
const COMPANY_API = "/api/companies";

async function readApiJson(response, action) {
  const contentType = response.headers.get("content-type") || "";
  const isJson = contentType.toLowerCase().includes("json");
  if (!response.ok && !isJson) {
    throw new Error(
      `${action} failed (HTTP ${response.status}): the server returned ${contentType || "an unknown content type"}.`
    );
  }
  if (!isJson) {
    throw new Error(
      `${action} failed (HTTP ${response.status}): expected JSON but received ${contentType || "an unknown content type"}.`
    );
  }

  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error(`${action} failed: the server returned invalid JSON.`);
  }

  if (!response.ok) {
    throw new Error(
      result?.message || `${action} failed (HTTP ${response.status}).`
    );
  }
  return result;
}

function EditItem() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [employees, setEmployees] = useState([]);
  const [companies, setCompanies] = useState([]);
  const [employeeError, setEmployeeError] = useState("");
  const [item, setItem] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [appTimezone, setAppTimezone] = useState("");
  const [timezoneError, setTimezoneError] = useState("");
  const [recipients, setRecipients] = useState([]);
  const [recipientError, setRecipientError] = useState("");

  useEffect(() => {
    let active = true;

    getCalendarSettings()
      .then(settings => {
        if (active) setAppTimezone(settings.timezone);
      })
      .catch(settingsError => {
        if (active) {
          setTimezoneError(settingsError.message || "Unable to load application timezone.");
        }
      });

    getRecipients({ status: "active" })
      .then(loadedRecipients => {
        if (active) setRecipients(loadedRecipients);
      })
      .catch(loadError => {
        if (active) {
          setRecipientError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load recipients."
          );
        }
      });

    const loadData = async () => {
      setLoading(true);
      setError("");
      setItem(null);

      try {
        const [itemResponse, companyResponse] = await Promise.all([
          apiFetch(`${ITEM_API}/${id}`),
          apiFetch(COMPANY_API)
        ]);
        const [itemData, companyData] = await Promise.all([
          readApiJson(itemResponse, "Loading item"),
          readApiJson(companyResponse, "Loading companies")
        ]);

        if (!itemData || typeof itemData !== "object" || Array.isArray(itemData)) {
          throw new Error("The item server returned an invalid item.");
        }
        if (!Array.isArray(companyData)) {
          throw new Error("The company server returned an invalid list.");
        }
        if (!Object.hasOwn(itemData, "company_id")) {
          throw new Error("The item server response is missing company_id.");
        }
        if (
          itemData.company_id !== null &&
          !companyData.some(
            company => String(company.id) === String(itemData.company_id)
          )
        ) {
          throw new Error("The item's assigned company could not be loaded.");
        }

        if (!active) {
          return;
        }
        setItem({
          ...itemData,
          issue_date: getDateTimeInputValue(itemData.issue_date),
          expiry_date: getDateTimeInputValue(itemData.expiry_date),
          reminder_rule_codes: Array.isArray(itemData.reminder_rule_codes)
            ? itemData.reminder_rule_codes
            : [],
          reminder_time: itemData.reminder_time || "",
          notification_channels: Array.isArray(itemData.notification_channels)
            ? itemData.notification_channels
            : [],
          recipient_ids: Array.isArray(itemData.recipient_ids)
            ? itemData.recipient_ids.map(String)
            : []
        });
        setCompanies(companyData);

        try {
          const employeeResponse = await apiFetch(EMPLOYEE_API);
          const employeeData = await readApiJson(employeeResponse, "Loading employees");
          if (!Array.isArray(employeeData)) {
            throw new Error("The employee server returned an invalid list.");
          }
          if (!active) {
            return;
          }
          setEmployees(employeeData);
          setEmployeeError("");
        } catch (loadError) {
          if (!active) {
            return;
          }
          setEmployees([]);
          setEmployeeError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load employees."
          );
        }

      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Unable to load item.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    loadData();

    return () => {
      active = false;
    };
  }, [id]);

  const handleChange = (e) => {
    setItem(prev => ({
      ...prev,
      [e.target.name]: e.target.value,
      ...(e.target.name === "company_id" ? { recipient_ids: [] } : {})
    }));

    setError("");
  };

  const toggleSelection = (field, value) => {
    setItem(previous => ({
      ...previous,
      [field]: previous[field].includes(value)
        ? previous[field].filter(selected => selected !== value)
        : [...previous[field], value]
    }));
    setError("");
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    const issueDateTime = normalizeDateTimeInput(item.issue_date);
    const expiryDateTime = normalizeDateTimeInput(item.expiry_date);

    if (
      !item.item_name.trim() ||
      !item.category ||
      !item.company_id ||
      !issueDateTime ||
      !expiryDateTime
    ) {
      setError("Please fill in all required fields.");
      return;
    }

    if (!appTimezone) {
      setError("The configured application timezone is unavailable.");
      return;
    }

    if (expiryDateTime < issueDateTime) {
      setError("Expiry date cannot be earlier than issue date.");
      return;
    }

    if (item.reminder_rule_codes.length === 0) {
      setError("Select at least one reminder rule.");
      return;
    }

    if (
      item.notification_channels.length > 0 &&
      item.recipient_ids.length === 0
    ) {
      setError("Select at least one recipient for the chosen notification channels.");
      return;
    }

    if (item.employee_id && employees.length > 0 && !employees.some(
      emp => String(emp.id) === String(item.employee_id)
    )) {
      setError("Please select a valid employee.");
      return;
    }

    try {
      setSaving(true);
      const response = await apiFetch(`${ITEM_API}/${id}`, {
        method: "PUT",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          item_name: item.item_name.trim(),
          category: item.category,
          company_id: Number(item.company_id),
          employee_id: item.employee_id ? Number(item.employee_id) : null,
          issue_date: issueDateTime,
          expiry_date: expiryDateTime,
          reminder_rule_codes: item.reminder_rule_codes,
          reminder_time: item.reminder_time || null,
          notification_channels: item.notification_channels,
          recipient_ids: item.recipient_ids
        })
      });
      await readApiJson(response, "Updating item");

    } catch (requestError) {
      console.error("Unable to update item:", requestError);
      setError(requestError instanceof Error
        ? requestError.message
        : "Unable to update item.");
      return;
    } finally {
      setSaving(false);
    }

    alert("Item updated successfully!");
    navigate("/items");
  };

  if (loading) {
    return <div className="item-loading">Loading item details...</div>;
  }

  if (!item) {
    return (
      <div className="item-not-found">
        <h2>Item Not Found</h2>
        <p>{error}</p>
        <button onClick={() => navigate("/items")}>
          Back to Items
        </button>
      </div>
    );
  }

  return (
    <div className="item-form-page">

      <div className="item-form-header">
        <div>
          <h1>Edit Item</h1>
          <p>Update the registered item information.</p>
        </div>

        <button
          className="item-back-btn"
          onClick={() => navigate("/items")}
        >
          <ArrowLeft size={17} />
          Back to Items
        </button>
      </div>

      <div className="item-form-card">

        <div className="item-form-title">
          <div className="item-form-title-icon">
            <Package size={25} />
          </div>
          <div>
            <h2>Update Item Information</h2>
            <p>Modify the required details below.</p>
          </div>
        </div>

        {(error || timezoneError) && (
          <div className="item-error-message">{error || timezoneError}</div>
        )}

        <form onSubmit={handleSubmit}>

          <div className="item-form-grid">

            <div className="item-input-group">
              <label>Item ID</label>
              <input value={item.item_id} disabled />
              <small>Item ID cannot be changed.</small>
            </div>

            <div className="item-input-group">
              <label>Item Name <span>*</span></label>
              <input
                name="item_name"
                value={item.item_name}
                onChange={handleChange}
                required
                maxLength={150}
              />
            </div>

            <div className="item-input-group">
              <label>Company <span>*</span></label>
              <select
                name="company_id"
                value={item.company_id ?? ""}
                onChange={handleChange}
                required
              >
                <option value="">Select Company</option>
                {companies.map(company => (
                  <option key={company.id} value={company.id}>
                    {company.company_name}{company.active ? "" : " (Inactive)"}
                  </option>
                ))}
              </select>
            </div>

            <div className="item-input-group">
              <label>Category <span>*</span></label>
              <select
                name="category"
                value={item.category}
                onChange={handleChange}
                required
              >
                <option value="">Select Category</option>
                {categories.map(category => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </select>
            </div>

            <div className="item-input-group">
              <label>Assigned Employee (Optional)</label>
              <select
                name="employee_id"
                value={item.employee_id ?? ""}
                onChange={handleChange}
              >
                <option value="">No employee assigned</option>
                {employees.map(employee => (
                  <option key={employee.id} value={employee.id}>
                    {employee.name} ({employee.email})
                  </option>
                ))}
              </select>
              {employeeError && (
                <small className="item-field-error">{employeeError}</small>
              )}
            </div>

            <div className="item-input-group">
              <label>Issue Date &amp; Time <span>*</span></label>
              <input
                type="datetime-local"
                step="1"
                name="issue_date"
                value={item.issue_date}
                onChange={handleChange}
                required
              />
            </div>

            <div className="item-input-group">
              <label>Expiry Date &amp; Time <span>*</span></label>
              <input
                type="datetime-local"
                step="1"
                name="expiry_date"
                value={item.expiry_date}
                min={item.issue_date || undefined}
                onChange={handleChange}
                required
              />
            </div>
            <p className="item-form-timezone">
              Times use the configured application timezone: {appTimezone || "Loading..."}
            </p>

          </div>

          <section className="item-reminder-config" aria-labelledby="item-reminder-heading">
            <div className="item-reminder-heading">
              <h3 id="item-reminder-heading">Reminder Configuration</h3>
              <p>Choose rules, an optional time override, channels, and company recipients.</p>
            </div>
            <fieldset className="item-reminder-fieldset">
              <legend>Reminder rules</legend>
              <div className="item-reminder-options">
                {ITEM_REMINDER_RULES.map(rule => (
                  <label key={rule.code} className="item-reminder-option">
                    <input
                      type="checkbox"
                      checked={item.reminder_rule_codes.includes(rule.code)}
                      onChange={() => toggleSelection("reminder_rule_codes", rule.code)}
                    />
                    <span>{rule.label}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <div className="item-reminder-config-grid">
              <label className="item-input-group">
                <span>Reminder Time (optional)</span>
                <input
                  type="time"
                  name="reminder_time"
                  value={item.reminder_time}
                  onChange={handleChange}
                />
                <small>Leave blank to use the expiry time. Uses {appTimezone || "the application timezone"}.</small>
              </label>
              <fieldset className="item-reminder-fieldset">
                <legend>Notification channels</legend>
                <div className="item-reminder-options">
                  {["email", "slack"].map(channel => (
                    <label key={channel} className="item-reminder-option">
                      <input
                        type="checkbox"
                        checked={item.notification_channels.includes(channel)}
                        onChange={() => toggleSelection("notification_channels", channel)}
                      />
                      <span>{channel === "email" ? "Email" : "Slack"}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>
            <fieldset className="item-reminder-fieldset">
              <legend>Recipients</legend>
              {recipientError ? (
                <small className="item-field-error">{recipientError}</small>
              ) : (
                <div className="item-reminder-options item-recipient-options">
                  {recipients
                    .filter(recipient => recipient.companyId === String(item.company_id))
                    .map(recipient => (
                      <label key={recipient.id} className="item-reminder-option">
                        <input
                          type="checkbox"
                          checked={item.recipient_ids.includes(String(recipient.id))}
                          onChange={() => toggleSelection("recipient_ids", String(recipient.id))}
                        />
                        <span>{recipientLabel(recipient)}</span>
                      </label>
                    ))}
                  {item.company_id && !recipients.some(
                    recipient => recipient.companyId === String(item.company_id)
                  ) && (
                    <small>No recipients are configured for this company yet. Add recipients from the Recipients page.</small>
                  )}
                </div>
              )}
            </fieldset>
          </section>

          <div className="item-form-actions">

            <button
              type="button"
              className="item-cancel-btn"
              onClick={() => navigate("/items")}
            >
              Cancel
            </button>

            <button type="submit" className="item-submit-btn" disabled={saving || !appTimezone}>
              <Save size={17} />
              {saving ? "Updating..." : "Update Item"}
            </button>

          </div>

        </form>
      </div>
    </div>
  );
}

export default EditItem;
