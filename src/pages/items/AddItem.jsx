
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, Save, Package } from "lucide-react";
import { apiFetch } from "../../services/apiClient";
import { getCalendarSettings } from "../../services/calendarService";
import { getRecipients } from "../../services/recipientApiService";
import { normalizeDateTimeInput } from "../../utils/dateUtils";
import { ITEM_REMINDER_RULES, recipientLabel } from "./reminderOptions";
import "../../styles/items.css";

const EMPLOYEE_API = "/api/employees";
const COMPANY_API = "/api/companies/active";
const ITEM_API = "/api/items";

const categories = [
  "Certifications",
  "Contracts",
  "Licenses",
  "Documents",
  "Appointments",
  "Internal Deadlines",
  "Other"
];

function AddItem() {
  const navigate = useNavigate();

  const [employees, setEmployees] = useState([]);
  const [loadingEmployees, setLoadingEmployees] = useState(true);
  const [employeeError, setEmployeeError] = useState("");
  const [companies, setCompanies] = useState([]);
  const [loadingCompanies, setLoadingCompanies] = useState(true);
  const [companyError, setCompanyError] = useState("");
  const [appTimezone, setAppTimezone] = useState("");
  const [recipients, setRecipients] = useState([]);
  const [recipientError, setRecipientError] = useState("");

  const [formData, setFormData] = useState({
    item_name: "",
    category: "",
    company_id: "",
    employee_id: "",
    issue_date: "",
    expiry_date: "",
    reminder_rule_codes: [],
    reminder_time: "",
    notification_channels: [],
    recipient_ids: []
  });

  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    getCalendarSettings()
      .then(settings => {
        if (active) setAppTimezone(settings.timezone);
      })
      .catch(settingsError => {
        if (active) {
          setError(settingsError.message || "Unable to load application timezone.");
        }
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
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
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const fetchEmployees = async () => {
      try {
        const response = await apiFetch(EMPLOYEE_API, {
          method: "GET",
          credentials: "include"
        });

        if (!response.ok) {
          throw new Error("Unable to load employees.");
        }

        const data = await response.json();

        const employeeList = Array.isArray(data)
          ? data
          : data.employees || data.data || [];

        setEmployees(employeeList);
      } catch (err) {
        setEmployeeError(err.message);
      } finally {
        setLoadingEmployees(false);
      }
    };

    fetchEmployees();
  }, []);

  useEffect(() => {
    let active = true;
    apiFetch(COMPANY_API)
      .then(async response => {
        const data = await response.json();
        if (!response.ok) {
          throw new Error(data.message || "Unable to load companies.");
        }
        if (!Array.isArray(data)) {
          throw new Error("The company server returned an invalid list.");
        }
        if (active) {
          setCompanies(data);
          setCompanyError("");
        }
      })
      .catch(loadError => {
        if (active) {
          setCompanyError(
            loadError instanceof Error
              ? loadError.message
              : "Unable to load companies."
          );
        }
      })
      .finally(() => {
        if (active) {
          setLoadingCompanies(false);
        }
      });

    return () => {
      active = false;
    };
  }, []);

  const handleChange = (e) => {
    const { name, value } = e.target;

    setFormData(prev => ({
      ...prev,
      [name]: value,
      ...(name === "company_id" ? { recipient_ids: [] } : {})
    }));

    setError("");
  };

  const toggleSelection = (field, value) => {
    setFormData(previous => ({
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

    const {
      item_name,
      category,
      company_id,
      employee_id,
      issue_date,
      expiry_date,
      reminder_rule_codes,
      reminder_time,
      notification_channels,
      recipient_ids
    } = formData;

    const issueDateTime = normalizeDateTimeInput(issue_date);
    const expiryDateTime = normalizeDateTimeInput(expiry_date);

    if (!item_name.trim() || !category || !company_id ||
        !issueDateTime || !expiryDateTime) {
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

    if (reminder_rule_codes.length === 0) {
      setError("Select at least one reminder rule.");
      return;
    }

    if (notification_channels.length > 0 && recipient_ids.length === 0) {
      setError("Select at least one recipient for the chosen notification channels.");
      return;
    }

    if (employee_id && !employees.some(
      emp => String(emp.id) === String(employee_id)
    )) {
      setError("Please select a valid employee.");
      return;
    }

    try {
      setSaving(true);
      const response = await apiFetch(ITEM_API, {
        method: "POST",
        headers: {
          "Content-Type": "application/json"
        },
        body: JSON.stringify({
          item_name: item_name.trim(),
          category,
          company_id: Number(company_id),
          employee_id: employee_id ? Number(employee_id) : null,
          issue_date: issueDateTime,
          expiry_date: expiryDateTime,
          reminder_rule_codes,
          reminder_time: reminder_time || null,
          notification_channels,
          recipient_ids
        })
      });
      const result = await response.json();

      if (!response.ok) {
        throw new Error(result.message || "Unable to add item.");
      }

    } catch (requestError) {
      console.error("Unable to add item:", requestError);
      setError(requestError.message || "Unable to add item.");
      return;
    } finally {
      setSaving(false);
    }

    setSuccess(true);
    setTimeout(() => {
      navigate("/items");
    }, 1000);
  };

  return (
    <div className="item-form-page">

      <div className="item-form-header">
        <div>
          <h1>Add New Item</h1>
          <p>Register an item and assign it to a company.</p>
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
            <h2>Item Information</h2>
            <p>Enter the required item details below.</p>
          </div>
        </div>

        {error && <div className="item-error-message">{error}</div>}

        {success && (
          <div className="item-success-message">
            Item added successfully!
          </div>
        )}

        <form onSubmit={handleSubmit}>

          <div className="item-form-grid">

            <div className="item-input-group">
              <label>Item ID</label>
              <input
                type="text"
                value="Automatically Generated"
                disabled
                className="item-auto-id"
              />
              <small>Item ID will be generated automatically.</small>
            </div>

            <div className="item-input-group">
              <label>Item Name <span>*</span></label>
              <input
                type="text"
                name="item_name"
                placeholder="Enter item name"
                value={formData.item_name}
                onChange={handleChange}
                maxLength={150}
                required
              />
            </div>

            <div className="item-input-group">
              <label>Company <span>*</span></label>
              <select
                name="company_id"
                value={formData.company_id}
                onChange={handleChange}
                disabled={loadingCompanies || companies.length === 0}
                required
              >
                <option value="">
                  {loadingCompanies ? "Loading companies..." : "Select Company"}
                </option>
                {companies.map(company => (
                  <option key={company.id} value={company.id}>
                    {company.company_name}
                  </option>
                ))}
              </select>
              {companyError && (
                <small className="item-field-error">{companyError}</small>
              )}
              {!loadingCompanies && !companyError && companies.length === 0 && (
                <small className="item-field-error">
                  No active companies found.
                </small>
              )}
            </div>

            <div className="item-input-group">
              <label>Category <span>*</span></label>
              <select
                name="category"
                value={formData.category}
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
                value={formData.employee_id}
                onChange={handleChange}
                disabled={loadingEmployees}
              >
                <option value="">
                  {loadingEmployees
                    ? "Loading employees..."
                    : "No employee assigned"}
                </option>

                {employees.map(employee => (
                  <option key={employee.id} value={employee.id}>
                    {employee.name} ({employee.email})
                  </option>
                ))}
              </select>

              {employeeError && (
                <small className="item-field-error">
                  {employeeError}
                </small>
              )}

            </div>

            <div className="item-input-group">
              <label>Issue Date &amp; Time <span>*</span></label>
              <input
                type="datetime-local"
                step="1"
                name="issue_date"
                value={formData.issue_date}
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
                value={formData.expiry_date}
                onChange={handleChange}
                min={formData.issue_date || undefined}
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
                      checked={formData.reminder_rule_codes.includes(rule.code)}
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
                  value={formData.reminder_time}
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
                        checked={formData.notification_channels.includes(channel)}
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
                    .filter(recipient => recipient.companyId === String(formData.company_id))
                    .map(recipient => (
                      <label key={recipient.id} className="item-reminder-option">
                        <input
                          type="checkbox"
                          checked={formData.recipient_ids.includes(String(recipient.id))}
                          onChange={() => toggleSelection("recipient_ids", String(recipient.id))}
                        />
                        <span>{recipientLabel(recipient)}</span>
                      </label>
                    ))}
                  {!formData.company_id && (
                    <small>Select a company to view its recipients.</small>
                  )}
                  {formData.company_id && !recipients.some(
                    recipient => recipient.companyId === String(formData.company_id)
                  ) && (
                    <small>No recipients are configured for this company yet. You can add recipients after saving the item.</small>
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

            <button
              type="submit"
              className="item-submit-btn"
              disabled={saving || loadingCompanies || companies.length === 0 || !appTimezone}
            >
              <Save size={17} />
              {saving ? "Saving..." : "Save Item"}
            </button>
          </div>

        </form>
      </div>
    </div>
  );
}

export default AddItem;
