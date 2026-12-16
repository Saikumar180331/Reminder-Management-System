import { useEffect, useMemo, useState } from "react";
import { Save, X } from "lucide-react";
import ChannelPreferences from "./ChannelPreferences";
import {
  getCompanies,
  getItemsForCompany
} from "../../../services/recipientApiService";
import {
  getCompanyEmailAddresses,
  isValidEmailAddress
} from "../../../services/companyEmailDraftService";
import { isEmployeeInactive } from "../../../services/recipientService";

function createInitialForm(recipient, employees) {
  if (!recipient) {
    return {
      companyId: "",
      itemRecordId: "",
      employeeId: "",
      employeeName: "",
      recipientName: "",
      email: "",
      employeeEmail: "",
      mobileNumber: "",
      slackUserId: "",
      slackChannel: "",
      channels: { email: false, sms: false, slack: false },
      status: "Active"
    };
  }

  const employee = employees.find(
    entry => String(entry.id) === String(recipient.employeeId)
  );

  return {
    companyId: recipient.companyId || "",
    itemRecordId: recipient.itemRecordId || "",
    employeeId: String(recipient.employeeId || ""),
    employeeName: recipient.employeeName || "",
    recipientName: recipient.employeeName || "",
    email: recipient.email || "",
    employeeEmail: recipient.employeeEmail || employee?.email || "",
    mobileNumber: recipient.mobileNumber || "",
    slackUserId: recipient.slackUserId || "",
    slackChannel: recipient.slackChannel || "",
    channels: {
      email: Boolean(recipient.channels?.email),
      sms: Boolean(recipient.channels?.sms),
      slack: Boolean(recipient.channels?.slack)
    },
    status: isEmployeeInactive(employee)
      ? "Inactive"
      : recipient.status || "Active"
  };
}

function RecipientForm({
  employees,
  initialRecipient,
  saving,
  onSubmit,
  onCancel
}) {
  const [form, setForm] = useState(
    () => createInitialForm(initialRecipient, employees)
  );
  const [errors, setErrors] = useState({});
  const [companies, setCompanies] = useState([]);
  const [companiesLoading, setCompaniesLoading] = useState(true);
  const [companiesError, setCompaniesError] = useState("");
  const [companyReloadKey, setCompanyReloadKey] = useState(0);
  const [items, setItems] = useState([]);
  const [itemsLoading, setItemsLoading] = useState(
    Boolean(initialRecipient?.companyId)
  );
  const [itemsError, setItemsError] = useState("");
  const [itemReloadKey, setItemReloadKey] = useState(0);
  const [emailSelection, setEmailSelection] = useState({
    companyId: "",
    addresses: []
  });
  const selectedEmailAddresses = emailSelection.companyId === form.companyId
    ? emailSelection.addresses
    : [];
  const { availableEmailAddresses, emailAddressError } = useMemo(() => {
    try {
      return {
        availableEmailAddresses: getCompanyEmailAddresses(form.companyId),
        emailAddressError: ""
      };
    } catch (error) {
      return {
        availableEmailAddresses: [],
        emailAddressError: error instanceof Error
          ? error.message
          : "Unable to load company email address drafts."
      };
    }
  }, [form.companyId]);
  const selectedEmployee = employees.find(
    employee => String(employee.id) === form.employeeId
  );
  const selectedEmployeeIsInactive = isEmployeeInactive(selectedEmployee);
  const currentEmployeeIsCached = employees.some(
    employee => String(employee.id) === form.employeeId
  );

  useEffect(() => {
    let active = true;

    getCompanies()
      .then(result => {
        if (active) {
          setCompanies(result);
          setCompaniesError("");
        }
      })
      .catch(error => {
        if (active) {
          setCompaniesError(
            error instanceof Error ? error.message : "Unable to load companies."
          );
        }
      })
      .finally(() => {
        if (active) {
          setCompaniesLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [companyReloadKey]);

  useEffect(() => {
    let active = true;

    if (!form.companyId) {
      return () => {
        active = false;
      };
    }

    getItemsForCompany(form.companyId)
      .then(result => {
        if (active) {
          setItems(result);
        }
      })
      .catch(error => {
        if (active) {
          setItemsError(
            error instanceof Error ? error.message : "Unable to load items."
          );
        }
      })
      .finally(() => {
        if (active) {
          setItemsLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [form.companyId, itemReloadKey]);

  const handleChange = event => {
    const { name, value } = event.target;

    setForm(previous => ({ ...previous, [name]: value }));
    setErrors(previous => ({ ...previous, [name]: "" }));
  };

  const handleEmployeeChange = event => {
    const employee = employees.find(
      entry => String(entry.id) === event.target.value
    );

    if (!employee) {
      setForm(previous => ({
        ...previous,
        employeeId: "",
        employeeName: "",
        recipientName: "",
        employeeEmail: "",
        mobileNumber: ""
      }));
      setErrors(previous => ({ ...previous, employeeId: "" }));
      return;
    }

    setForm(previous => ({
      ...previous,
      employeeId: String(employee.id),
      employeeName: employee.name || "",
      recipientName: employee.name || "",
      employeeEmail: employee.email || "",
      mobileNumber: employee.phone || employee.mobileNumber || "",
      status: isEmployeeInactive(employee) ? "Inactive" : previous.status
    }));
    setErrors(previous => ({ ...previous, employeeId: "" }));
  };

  const handleCompanyChange = event => {
    const companyId = event.target.value;
    setForm(previous => ({
      ...previous,
      companyId,
      itemRecordId: ""
    }));
    setEmailSelection({ companyId, addresses: [] });
    setItems([]);
    setItemsError("");
    setItemsLoading(Boolean(companyId));
    setErrors(previous => ({
      ...previous,
      companyId: "",
      itemRecordId: ""
    }));
  };

  const reloadCompanies = () => {
    setCompaniesLoading(true);
    setCompaniesError("");
    setCompanyReloadKey(value => value + 1);
  };

  const reloadItems = () => {
    setItemsLoading(true);
    setItemsError("");
    setItems([]);
    setItemReloadKey(value => value + 1);
  };

  const handleChannelChange = (channel, enabled) => {
    setForm(previous => ({
      ...previous,
      channels: { ...previous.channels, [channel]: enabled }
    }));
    setErrors(previous => ({ ...previous, channels: "" }));
  };

  const validate = () => {
    const nextErrors = {};

    if (!form.companyId) {
      nextErrors.companyId = "Select a company.";
    }
    if (!form.itemRecordId) {
      nextErrors.itemRecordId = "Select an item.";
    }
    if (form.email.trim() && !isValidEmailAddress(form.email)) {
      nextErrors.email = "Enter a valid email address.";
    }
    if (!Object.values(form.channels).some(Boolean)) {
      nextErrors.channels = "Enable at least one notification channel.";
    }
    setErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const handleSubmit = event => {
    event.preventDefault();

    if (!validate()) {
      return;
    }

    const employee = selectedEmployee || null;

    onSubmit({
      ...form,
      recipientName: form.recipientName.trim(),
      email: form.email.trim().toLowerCase(),
      mobileNumber: form.mobileNumber.trim(),
      slackUserId: form.slackUserId.trim(),
      slackChannel: form.slackChannel.trim(),
      employeeName: employee?.name || form.employeeName,
      employee
    });
  };

  return (
    <form className="recipient-form" onSubmit={handleSubmit} noValidate>
      <section className="recipient-form-section">
        <div className="recipient-form-section-heading">
          <div>
            <h2>Recipient Information</h2>
            <p>
              Choose a company and one of its items. Employee assignment is optional.
            </p>
          </div>
        </div>

        <div className="recipient-form-grid">
          <div className="recipient-field">
            <label htmlFor="recipientCompany">Company <span>*</span></label>
            <select
              id="recipientCompany"
              value={form.companyId}
              onChange={handleCompanyChange}
              disabled={companiesLoading || Boolean(companiesError)}
              required
            >
              <option value="">Select a company</option>
              {companies.map(company => (
                <option key={company.id} value={company.id}>
                  {company.company_name}
                </option>
              ))}
            </select>
            {companiesError && (
              <small className="recipient-field-error" role="alert">
                {companiesError}{" "}
                <button
                  type="button"
                  onClick={reloadCompanies}
                >
                  Retry
                </button>
              </small>
            )}
            {errors.companyId && <small className="recipient-field-error">{errors.companyId}</small>}
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientItem">Item <span>*</span></label>
            <select
              id="recipientItem"
              value={form.itemRecordId}
              onChange={event => {
                setForm(previous => ({
                  ...previous,
                  itemRecordId: event.target.value
                }));
                setErrors(previous => ({ ...previous, itemRecordId: "" }));
              }}
              disabled={!form.companyId || itemsLoading || Boolean(itemsError)}
              required
            >
              <option value="">
                {itemsLoading ? "Loading items..." : "Select an item"}
              </option>
              {items.map(item => (
                <option key={item.id} value={item.id}>
                  {item.item_name} · {item.item_id}
                </option>
              ))}
            </select>
            {itemsError && (
              <small className="recipient-field-error" role="alert">
                {itemsError}{" "}
                <button
                  type="button"
                  onClick={reloadItems}
                >
                  Retry
                </button>
              </small>
            )}
            {errors.itemRecordId && <small className="recipient-field-error">{errors.itemRecordId}</small>}
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientEmployee">Employee</label>
            <select
              id="recipientEmployee"
              value={form.employeeId}
              onChange={handleEmployeeChange}
            >
              <option value="">No employee assigned</option>
              {initialRecipient && form.employeeId && !currentEmployeeIsCached && (
                <option value={form.employeeId}>
                  {form.employeeName || "Saved employee"} (not in current cache)
                </option>
              )}
              {employees.map(employee => (
                <option key={employee.id} value={employee.id}>
                  {employee.name} · {employee.email}
                </option>
              ))}
            </select>
            {errors.employeeId && <small className="recipient-field-error">{errors.employeeId}</small>}
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientEmployeeId">Employee ID</label>
            <input id="recipientEmployeeId" type="text" value={form.employeeId} disabled />
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientName">Employee Name</label>
            <input
              autoComplete="name"
              id="recipientName"
              placeholder="Populated from employee"
              type="text"
              value={form.employeeName}
              readOnly
            />
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientEmail">Email Address</label>
            <input
              autoComplete="email"
              id="recipientEmail"
              name="employeeEmail"
              placeholder="name@example.com"
              type="email"
              value={form.employeeEmail}
              readOnly
            />
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientMobile">Mobile Number</label>
            <input
              autoComplete="tel"
              id="recipientMobile"
              name="mobileNumber"
              placeholder="+1 (212) 555-0123"
              type="tel"
              value={form.mobileNumber}
              readOnly
            />
          </div>

          <div className="recipient-field">
            <label htmlFor="recipientStatus">Recipient Status</label>
            <select
              id="recipientStatus"
              name="status"
              value={form.status}
              onChange={handleChange}
            >
              <option disabled={selectedEmployeeIsInactive} value="Active">Active</option>
              <option value="Inactive">Inactive</option>
            </select>
          </div>
        </div>
      </section>

      <section className="recipient-form-section">
        <div className="recipient-form-section-heading">
          <div>
            <h2>Slack Configuration</h2>
            <p>Slack user and channel details are optional.</p>
          </div>
        </div>
        <div className="recipient-form-grid recipient-form-grid-two">
          <div className="recipient-field">
            <label htmlFor="slackUserId">Slack User ID</label>
            <input
              id="slackUserId"
              name="slackUserId"
              placeholder="e.g. U012ABC34"
              type="text"
              value={form.slackUserId}
              onChange={handleChange}
            />
            {errors.slackUserId && <small className="recipient-field-error">{errors.slackUserId}</small>}
          </div>
          <div className="recipient-field">
            <label htmlFor="slackChannel">Slack Channel</label>
            <input
              id="slackChannel"
              name="slackChannel"
              placeholder="e.g. #reminders"
              type="text"
              value={form.slackChannel}
              onChange={handleChange}
            />
            {errors.slackChannel && <small className="recipient-field-error">{errors.slackChannel}</small>}
          </div>
        </div>
      </section>

      <section className="recipient-form-section">
        <div className="recipient-form-section-heading">
          <div>
            <h2>Email Configuration</h2>
            <p>The existing email field remains connected to recipient saving.</p>
          </div>
        </div>
        <div className="recipient-form-grid recipient-form-grid-two">
          <div className="recipient-field">
            <label htmlFor="configurationEmail">Email Address</label>
            <input
              autoComplete="email"
              id="configurationEmail"
              name="email"
              placeholder="recipient@gmail.com"
              type="email"
              value={form.email}
              onChange={handleChange}
            />
            {errors.email && <small className="recipient-field-error">{errors.email}</small>}
          </div>
          <div className="recipient-field recipient-email-selection-field">
            <label htmlFor="receivingEmailAddresses">
              Select Receiving Email Addresses
            </label>
            <select
              id="receivingEmailAddresses"
              multiple
              size={Math.min(Math.max(availableEmailAddresses.length, 2), 5)}
              value={selectedEmailAddresses}
              onChange={event => {
                setEmailSelection({
                  companyId: form.companyId,
                  addresses: Array.from(
                    event.target.selectedOptions,
                    option => option.value
                  )
                });
              }}
              disabled={!form.companyId || availableEmailAddresses.length === 0}
            >
              {availableEmailAddresses.map(address => (
                <option key={address} value={address}>{address}</option>
              ))}
            </select>
            <small className="recipient-field-hint">
              Hold Ctrl (Windows) or Command (Mac) to select multiple addresses.
            </small>
            {!form.companyId ? (
              <small className="recipient-field-hint">Select a company to view its addresses.</small>
            ) : availableEmailAddresses.length === 0 ? (
              <small className="recipient-field-hint">
                {emailAddressError ||
                  "No addresses configured. Add browser-session drafts from Email Configuration on the Recipients page."}
              </small>
            ) : null}
            {emailAddressError && availableEmailAddresses.length > 0 && (
              <small className="recipient-field-error" role="alert">{emailAddressError}</small>
            )}
            {selectedEmailAddresses.length > 0 && (
              <ul className="recipient-selected-email-list" aria-label="Selected email addresses">
                {selectedEmailAddresses.map(address => (
                  <li key={address}>
                    <span>{address}</span>
                    <button
                      aria-label={`Remove ${address}`}
                      type="button"
                      onClick={() => setEmailSelection(current => ({
                        companyId: form.companyId,
                        addresses: current.addresses.filter(
                          selected => selected !== address
                        )
                      }))}
                    >
                      <X size={14} />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <small className="recipient-email-draft-hint">
              Selections are UI-only and are not saved with this recipient until backend
              support is added.
            </small>
          </div>
        </div>
      </section>

      <ChannelPreferences
        channels={form.channels}
        onChange={handleChannelChange}
        values={form}
      />
      {errors.channels && <p className="recipient-field-error">{errors.channels}</p>}

      <div className="recipient-form-actions">
        <button
          className="recipient-button recipient-button-secondary"
          disabled={saving}
          type="button"
          onClick={onCancel}
        >
          <X size={17} />
          Cancel
        </button>
        <button
          className="recipient-button recipient-button-primary"
          disabled={saving}
          type="submit"
        >
          <Save size={17} />
          {saving ? "Saving..." : initialRecipient ? "Save Changes" : "Save Recipient"}
        </button>
      </div>
    </form>
  );
}

export default RecipientForm;
