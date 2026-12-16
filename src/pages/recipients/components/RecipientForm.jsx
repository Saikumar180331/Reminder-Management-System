import { useEffect, useRef, useState } from "react";
import { ChevronDown, Plus, Save, X } from "lucide-react";
import ChannelPreferences from "./ChannelPreferences";
import {
  getCompanies,
  getItemsForCompany
} from "../../../services/recipientApiService";
import {
  getReceivingEmailSelections,
  getCompanyEmailAddresses,
  isValidEmailAddress,
  saveReceivingEmailSelections
} from "../../../services/companyEmailDraftService";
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
  const companyId = String(recipient?.companyId || "");
  const formKey = String(recipient?.id || "new-recipient");

  try {
    return {
      companyId,
      addresses: getReceivingEmailSelections(formKey, companyId),
      error: ""
    };
  } catch (error) {
    return {
      companyId,
      addresses: [],
      error: error instanceof Error
        ? error.message
        : "Unable to restore the saved email selection."
    };
  }
}

function getCompanyEmailState(companyId) {
  try {
    return {
      companyId: String(companyId || ""),
      addresses: getCompanyEmailAddresses(companyId),
      error: ""
    };
  } catch (error) {
    return {
      companyId: String(companyId || ""),
      addresses: [],
      error: error instanceof Error
        ? error.message
        : "Unable to load company email addresses."
    };
  }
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
  const emailFormKey = String(initialRecipient?.id || "new-recipient");
  const [emailSelection, setEmailSelection] = useState(
    () => getInitialEmailSelection(initialRecipient)
  );
  const [emailSelectionError, setEmailSelectionError] = useState(
    emailSelection.error
  );
  const [emailDropdownOpen, setEmailDropdownOpen] = useState(false);
  const [emailConfigurationOpen, setEmailConfigurationOpen] = useState(false);
  const [companyEmailState, setCompanyEmailState] = useState(
    () => getCompanyEmailState(form.companyId)
  );
  const emailDropdownRef = useRef(null);
  const currentCompanyEmailState = companyEmailState.companyId === form.companyId
    ? companyEmailState
    : getCompanyEmailState(form.companyId);
  const availableEmailAddresses = currentCompanyEmailState.addresses;
  const emailAddressError = currentCompanyEmailState.error;
  const selectedEmailAddresses = emailSelection.companyId === form.companyId
    ? emailSelection.addresses.filter(address =>
      availableEmailAddresses.includes(address)
    )
    : [];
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
    let selectedAddresses = [];
    let selectionError = "";
    if (!form.companyId && companyId) {
      try {
        const availableAddresses = getCompanyEmailAddresses(companyId);
        selectedAddresses = getReceivingEmailSelections(
          emailFormKey,
          companyId
        ).filter(address => availableAddresses.includes(address));
      } catch (error) {
        selectionError = error instanceof Error
          ? error.message
          : "Unable to restore the saved email selection.";
      }
    }

    setForm(previous => ({
      ...previous,
      companyId,
      itemRecordId: ""
    }));
    setCompanyEmailState(getCompanyEmailState(companyId));
    setEmailDropdownOpen(false);
    setEmailSelection({ companyId, addresses: selectedAddresses });
    setEmailSelectionError(selectionError);
    if (companyId) {
      try {
        saveReceivingEmailSelections(emailFormKey, companyId, selectedAddresses);
      } catch (error) {
        setEmailSelectionError(
          error instanceof Error
            ? error.message
            : "Unable to save the temporary email selection."
        );
      }
    }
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

  const updateEmailSelection = (address, selected) => {
    const nextAddresses = selected
      ? [...selectedEmailAddresses, address]
      : selectedEmailAddresses.filter(value => value !== address);
    const nextSelection = {
      companyId: form.companyId,
      addresses: nextAddresses
    };

    setEmailSelection(nextSelection);
    setEmailSelectionError("");
    try {
      saveReceivingEmailSelections(emailFormKey, form.companyId, nextAddresses);
    } catch (error) {
      setEmailSelectionError(
        error instanceof Error
          ? error.message
          : "Unable to save the temporary email selection."
      );
    }
  };

  const handleConfiguredEmailsChanged = (companyId, addresses) => {
    if (String(companyId) === String(form.companyId)) {
      setCompanyEmailState({
        companyId: String(companyId),
        addresses,
        error: ""
      });
    }
    if (String(companyId) !== String(form.companyId)) {
      return;
    }

    const filteredAddresses = selectedEmailAddresses.filter(address =>
      addresses.includes(address)
    );
    if (filteredAddresses.length !== selectedEmailAddresses.length) {
      const nextSelection = {
        companyId: form.companyId,
        addresses: filteredAddresses
      };
      setEmailSelection(nextSelection);
      try {
        saveReceivingEmailSelections(emailFormKey, form.companyId, filteredAddresses);
        setEmailSelectionError("");
      } catch (error) {
        setEmailSelectionError(
          error instanceof Error
            ? error.message
            : "Unable to update the temporary email selection."
        );
      }
    }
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
                    <li key={address}>
                      <span>{address}</span>
                      <button
                        aria-label={`Remove ${address}`}
                        type="button"
                        onClick={() => updateEmailSelection(address, false)}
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
                    {emailAddressError}
                  </p>
                ) : !form.companyId ? (
                  <p className="recipient-email-dropdown-empty">
                    Select a company to view its configured addresses.
                  </p>
                ) : availableEmailAddresses.length === 0 ? (
                  <p className="recipient-email-dropdown-empty">
                    No addresses configured for this company. Use Add Email to add addresses.
                  </p>
                ) : (
                  availableEmailAddresses.map(address => (
                    <label className="recipient-email-option" key={address}>
                      <input
                        checked={selectedEmailAddresses.includes(address)}
                        onChange={event =>
                          updateEmailSelection(address, event.target.checked)
                        }
                        type="checkbox"
                      />
                      <span>{address}</span>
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
        <small className="recipient-email-draft-hint">
          Receiving address selections are stored locally for this form only. They are
          not included in the backend recipient save and do not send email.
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
