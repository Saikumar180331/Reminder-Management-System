import { useEffect, useRef, useState } from "react";
import { ChevronDown, Plus, Save, X } from "lucide-react";
import ChannelPreferences from "./ChannelPreferences";
import {
  getCompanyEmailAddresses,
  getCompanies,
  getItemsForCompany
} from "../../../services/recipientApiService";
import {
  isValidEmailAddress
} from "../../../services/companyEmailDraftService";
import {
  getActiveCompanyEmailSelection,
  getAvailableOrSavedCompanyEmailSelection,
  resetCompanyEmailSelection,
  updateCompanyEmailSelection
} from "../../../services/recipientEmailSelection";
import { isEmployeeInactive } from "../../../services/recipientService";
import EmailConfigurationModal from "./EmailConfigurationModal";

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

function getInitialEmailSelection(recipient) {
  return {
    companyId: String(recipient?.companyId || ""),
    ids: Array.isArray(recipient?.companyEmailIds)
      ? recipient.companyEmailIds.map(String)
      : []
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
  const [companyEmailReloadKey, setCompanyEmailReloadKey] = useState(0);
  const [items, setItems] = useState([]);
  const [itemsLoading, setItemsLoading] = useState(
    Boolean(initialRecipient?.companyId)
  );
  const [itemsError, setItemsError] = useState("");
  const [itemReloadKey, setItemReloadKey] = useState(0);
  const [emailSelection, setEmailSelection] = useState(
    () => getInitialEmailSelection(initialRecipient)
  );
  const [emailSelectionError, setEmailSelectionError] = useState("");
  const [emailDropdownOpen, setEmailDropdownOpen] = useState(false);
  const [emailConfigurationOpen, setEmailConfigurationOpen] = useState(false);
  const [companyEmailState, setCompanyEmailState] = useState({
    companyId: "",
    addresses: [],
    loading: false,
    error: ""
  });
  const emailDropdownRef = useRef(null);
  const companyEmailStateMatches =
    companyEmailState.companyId === form.companyId &&
    companyEmailState.reloadKey === companyEmailReloadKey;
  const currentCompanyEmailState = companyEmailStateMatches
    ? companyEmailState
    : { addresses: [], loading: Boolean(form.companyId), error: "" };
  const availableEmailAddresses = currentCompanyEmailState.addresses;
  const emailAddressError = currentCompanyEmailState.error;
  const emailAddressesLoading = currentCompanyEmailState.loading;
  const selectedEmailIds = getActiveCompanyEmailSelection(
    emailSelection,
    form.companyId,
    availableEmailAddresses
  );
  const isInitialRecipientCompany =
    String(initialRecipient?.companyId || "") === String(form.companyId || "");
  const savedCompanyEmailAddresses =
    isInitialRecipientCompany &&
    Array.isArray(initialRecipient?.companyEmailAddresses)
      ? initialRecipient.companyEmailAddresses
      : [];
  const savedCompanyEmailIds = isInitialRecipientCompany
    ? [
      ...(Array.isArray(initialRecipient?.companyEmailIds)
        ? initialRecipient.companyEmailIds.map(String)
        : []),
      ...savedCompanyEmailAddresses.map(address => String(address.id))
    ]
    : [];
  const selectedIds = new Set(
    emailSelection.companyId === form.companyId
      ? emailSelection.ids.map(String)
      : []
  );
  const availableEmailIds = new Set(
    availableEmailAddresses.map(address => String(address.id))
  );
  const unavailableSavedEmailAddresses = savedCompanyEmailAddresses
    .filter(address => {
      const id = String(address.id);
      return (
        savedCompanyEmailIds.includes(id) &&
        selectedIds.has(id) &&
        !availableEmailIds.has(id)
      );
    })
    .map(address => ({
      ...address,
      id: String(address.id),
      isActive: emailAddressesLoading || emailAddressError
        ? Boolean(address.isActive)
        : false
    }));
  const selectedEmailAddresses = emailSelection.companyId === form.companyId
    ? [
      ...availableEmailAddresses.filter(address =>
        selectedEmailIds.includes(address.id)
      ),
      ...unavailableSavedEmailAddresses
    ]
    : [];
  const selectedCompanyEmailIds = selectedEmailAddresses.map(
    address => address.id
  );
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

  useEffect(() => {
    let active = true;
    const companyId = String(form.companyId || "");

    if (!companyId) {
      return () => {
        active = false;
      };
    }

    getCompanyEmailAddresses(companyId)
      .then(addresses => {
        if (active) {
          const activeAddresses = addresses.filter(address => address.isActive);
          setCompanyEmailState({
            companyId,
            reloadKey: companyEmailReloadKey,
            addresses: activeAddresses,
            loading: false,
            error: ""
          });
          setEmailSelection(previous => {
            if (previous.companyId !== companyId) {
              return previous;
            }

            return {
              ...previous,
              ids: getAvailableOrSavedCompanyEmailSelection(
                previous,
                companyId,
                activeAddresses,
                String(initialRecipient?.companyId || "") === companyId
                  ? [
                    ...(Array.isArray(initialRecipient?.companyEmailIds)
                      ? initialRecipient.companyEmailIds
                      : []),
                    ...(Array.isArray(initialRecipient?.companyEmailAddresses)
                      ? initialRecipient.companyEmailAddresses.map(
                        address => address.id
                      )
                      : [])
                  ]
                  : []
              )
            };
          });
        }
      })
      .catch(error => {
        if (active) {
          setCompanyEmailState({
            companyId,
            reloadKey: companyEmailReloadKey,
            addresses: [],
            loading: false,
            error: error instanceof Error
              ? error.message
              : "Unable to load company email addresses."
          });
        }
      });

    return () => {
      active = false;
    };
  }, [form.companyId, companyEmailReloadKey, initialRecipient]);

  useEffect(() => {
    if (!emailDropdownOpen) {
      return undefined;
    }

    const closeOnOutsideClick = event => {
      if (!emailDropdownRef.current?.contains(event.target)) {
        setEmailDropdownOpen(false);
      }
    };

    document.addEventListener("pointerdown", closeOnOutsideClick);
    return () => document.removeEventListener("pointerdown", closeOnOutsideClick);
  }, [emailDropdownOpen]);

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
    setCompanyEmailState({
      companyId,
      reloadKey: companyEmailReloadKey,
      addresses: [],
      loading: Boolean(companyId),
      error: ""
    });
    setEmailDropdownOpen(false);
    setEmailSelection(resetCompanyEmailSelection(companyId));
    setEmailSelectionError("");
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

  const updateEmailSelection = (addressId, selected) => {
    setEmailSelection(previous =>
      updateCompanyEmailSelection(previous, form.companyId, addressId, selected)
    );
    setEmailSelectionError("");
  };

  const handleConfiguredEmailsChanged = companyId => {
    if (String(companyId) !== String(form.companyId)) {
      return;
    }

    setCompanyEmailState(previous => ({
      companyId: String(companyId),
      reloadKey: companyEmailReloadKey + 1,
      addresses: previous.addresses,
      loading: true,
      error: ""
    }));
    setCompanyEmailReloadKey(value => value + 1);
  };

  const validate = () => {
    const nextErrors = {};

    if (!form.companyId) {
      nextErrors.companyId = "Select a company.";
    }
    if (!form.itemRecordId) {
      nextErrors.itemRecordId = "Select an item.";
    }
    if (form.companyId && emailAddressesLoading) {
      nextErrors.companyEmailIds = "Wait for company email addresses to load.";
    } else if (form.companyId && emailAddressError) {
      nextErrors.companyEmailIds =
        "Company email addresses could not be verified. Retry before saving.";
    } else if (
      selectedEmailIds.some(id =>
        !availableEmailAddresses.some(address => address.id === id)
      )
    ) {
      nextErrors.companyEmailIds =
        "Refresh company email addresses before saving this selection.";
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
      companyEmailIds: selectedCompanyEmailIds,
      employee
    });
  };

  return (
    <>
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
        <div className="recipient-form-section-heading recipient-email-section-heading">
          <div>
            <h2>Email Configuration</h2>
          </div>
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={() => setEmailConfigurationOpen(true)}
          >
            <Plus size={16} />
            Add Email
          </button>
        </div>
        <div className="recipient-form-grid recipient-email-fields">
          <div className="recipient-field">
            <label htmlFor="configurationEmail">Email Address</label>
            <div className="recipient-email-address-control">
              <input
                autoComplete="email"
                id="configurationEmail"
                name="email"
                placeholder="recipient@gmail.com"
                type="email"
                value={form.email}
                onChange={handleChange}
              />
              {selectedEmailAddresses.length > 0 && (
                <ul className="recipient-selected-email-list" aria-label="Selected receiving email addresses">
                  {selectedEmailAddresses.map(address => (
                    <li key={address.id}>
                      <span>{address.emailAddress}</span>
                      {!address.isActive && (
                        <span className="recipient-selected-email-status">
                          Inactive
                        </span>
                      )}
                      <button
                        aria-label={`Remove ${address.emailAddress}`}
                        type="button"
                        onClick={() => updateEmailSelection(address.id, false)}
                      >
                        <X size={14} />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
            {errors.email && <small className="recipient-field-error">{errors.email}</small>}
          </div>
          <div
            className="recipient-field recipient-email-dropdown-field"
            ref={emailDropdownRef}
          >
            <label id="receivingEmailAddressesLabel">
              Select Receiving Email Addresses
            </label>
            <button
              aria-controls="receivingEmailAddressesOptions"
              aria-expanded={emailDropdownOpen}
              className="recipient-email-dropdown-trigger"
              id="receivingEmailAddresses"
              type="button"
              onClick={() => setEmailDropdownOpen(open => !open)}
            >
              <span>
                {selectedEmailAddresses.length
                  ? `${selectedEmailAddresses.length} email address${selectedEmailAddresses.length === 1 ? "" : "es"} selected`
                  : "Choose email addresses"}
              </span>
              <ChevronDown aria-hidden="true" size={17} />
            </button>
            {emailDropdownOpen && (
              <div
                aria-labelledby="receivingEmailAddressesLabel"
                className="recipient-email-dropdown-menu"
                id="receivingEmailAddressesOptions"
                role="group"
              >
                {emailAddressError ? (
                <p className="recipient-field-error" role="alert">
                  {emailAddressError}{" "}
                  <button
                    type="button"
                    onClick={() => setCompanyEmailReloadKey(value => value + 1)}
                  >
                    Retry
                  </button>
                  </p>
                ) : !form.companyId ? (
                  <p className="recipient-email-dropdown-empty">
                    Select a company to view its configured addresses.
                  </p>
              ) : emailAddressesLoading ? (
                <p className="recipient-email-dropdown-empty" role="status">
                  Loading company email addresses...
                </p>
                ) : availableEmailAddresses.length === 0 ? (
                  <p className="recipient-email-dropdown-empty">
                    No addresses configured for this company. Use Add Email to add addresses.
                  </p>
                ) : (
                  availableEmailAddresses.map(address => (
                  <label className="recipient-email-option" key={address.id}>
                      <input
                      checked={selectedEmailIds.includes(address.id)}
                        onChange={event =>
                        updateEmailSelection(address.id, event.target.checked)
                        }
                        type="checkbox"
                      />
                    <span>{address.emailAddress}</span>
                    </label>
                  ))
                )}
              </div>
            )}
            <small className="recipient-field-hint">
              Select one or multiple email addresses for this recipient.
            </small>
          </div>
        </div>
        {emailSelectionError && (
          <p className="recipient-field-error" role="alert">{emailSelectionError}</p>
        )}
        {errors.companyEmailIds && (
          <p className="recipient-field-error" role="alert">
            {errors.companyEmailIds}
          </p>
        )}
        <small className="recipient-email-draft-hint">
          Selected addresses are saved with this recipient for future email integration.
          They do not trigger email delivery.
        </small>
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
      {emailConfigurationOpen && (
        <EmailConfigurationModal
          initialCompanyId={form.companyId}
          onAddressesChanged={handleConfiguredEmailsChanged}
          onClose={() => setEmailConfigurationOpen(false)}
        />
      )}
    </>
  );
}

export default RecipientForm;
