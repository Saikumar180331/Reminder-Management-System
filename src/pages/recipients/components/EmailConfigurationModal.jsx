import { useEffect, useState } from "react";
import {
  Check,
  Mail,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
  X
} from "lucide-react";
import { createPortal } from "react-dom";
import {
  addCompanyEmailAddress,
  getCompanies,
  getCompanyEmailAddresses,
  setCompanyEmailAddressActive,
  updateCompanyEmailAddress
} from "../../../services/recipientApiService";
import { isValidEmailAddress } from "../../../services/companyEmailDraftService";

function EmailConfigurationModal({
  initialCompanyId = "",
  onAddressesChanged,
  onClose
}) {
  const [companies, setCompanies] = useState([]);
  const [companiesLoading, setCompaniesLoading] = useState(true);
  const [companiesError, setCompaniesError] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [addressReloadKey, setAddressReloadKey] = useState(0);
  const [addressState, setAddressState] = useState({
    companyId: "",
    reloadKey: -1,
    addresses: [],
    loading: false,
    error: ""
  });
  const [newAddress, setNewAddress] = useState("");
  const [editingAddressId, setEditingAddressId] = useState("");
  const [editingAddress, setEditingAddress] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const addressesMatch =
    addressState.companyId === companyId &&
    addressState.reloadKey === addressReloadKey;
  const addresses = addressesMatch ? addressState.addresses : [];
  const addressesLoading = Boolean(companyId) &&
    (!addressesMatch || addressState.loading);
  const addressesError = addressesMatch ? addressState.error : "";

  useEffect(() => {
    let active = true;

    getCompanies()
      .then(result => {
        if (active) {
          setCompanies(result);
          const preferredCompany = result.find(
            company => String(company.id) === String(initialCompanyId)
          );
          setCompanyId(
            preferredCompany
              ? String(preferredCompany.id)
              : result.length
                ? String(result[0].id)
                : ""
          );
        }
      })
      .catch(loadError => {
        if (active) {
          setCompaniesError(
            loadError instanceof Error ? loadError.message : "Unable to load companies."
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
  }, [initialCompanyId]);

  useEffect(() => {
    let active = true;

    if (!companyId) {
      return () => {
        active = false;
      };
    }

    getCompanyEmailAddresses(companyId, { includeInactive: true })
      .then(result => {
        if (active) {
          setAddressState({
            companyId,
            reloadKey: addressReloadKey,
            addresses: result,
            loading: false,
            error: ""
          });
        }
      })
      .catch(loadError => {
        if (active) {
          setAddressState({
            companyId,
            reloadKey: addressReloadKey,
            addresses: [],
            loading: false,
            error: loadError instanceof Error
              ? loadError.message
              : "Unable to load company email addresses."
          });
        }
      });

    return () => {
      active = false;
    };
  }, [companyId, addressReloadKey]);

  useEffect(() => {
    const closeOnEscape = event => {
      if (event.key === "Escape") {
        onClose();
      }
    };

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  const refreshAfterChange = () => {
    setAddressReloadKey(value => value + 1);
    onAddressesChanged?.(companyId);
  };

  const handleAddAddress = async event => {
    event.preventDefault();
    const address = newAddress.trim().toLowerCase();

    if (!isValidEmailAddress(address)) {
      setError("Enter a valid email address.");
      return;
    }

    setSaving(true);
    try {
      await addCompanyEmailAddress(companyId, address);
      setNewAddress("");
      setError("");
      refreshAfterChange();
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : "Unable to add the company email address."
      );
    } finally {
      setSaving(false);
    }
  };

  const beginEditAddress = address => {
    setEditingAddressId(address.id);
    setEditingAddress(address.emailAddress);
    setError("");
  };

  const handleUpdateAddress = async event => {
    event.preventDefault();
    const address = editingAddress.trim().toLowerCase();

    if (!isValidEmailAddress(address)) {
      setError("Enter a valid email address.");
      return;
    }

    setSaving(true);
    try {
      await updateCompanyEmailAddress(editingAddressId, address);
      setEditingAddressId("");
      setEditingAddress("");
      setError("");
      refreshAfterChange();
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : "Unable to update the company email address."
      );
    } finally {
      setSaving(false);
    }
  };

  const handleSetAddressActive = async (address, active) => {
    if (
      !active &&
      !window.confirm(`Deactivate ${address.emailAddress} for this company?`)
    ) {
      return;
    }

    setSaving(true);
    try {
      await setCompanyEmailAddressActive(address.id, active);
      setError("");
      refreshAfterChange();
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : "Unable to update the company email address."
      );
    } finally {
      setSaving(false);
    }
  };

  return createPortal((
    <div
      className="recipient-modal-backdrop"
      onMouseDown={event => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <section
        aria-labelledby="email-configuration-title"
        aria-modal="true"
        className="recipient-email-config-modal"
        role="dialog"
      >
        <header className="recipient-quick-view-header">
          <div className="recipient-email-config-title">
            <span className="recipient-editor-icon"><Mail size={21} /></span>
            <div>
              <span className="recipient-eyebrow">Recipients &amp; Channels</span>
              <h2 id="email-configuration-title">Email Configuration</h2>
            </div>
          </div>
          <button
            aria-label="Close email configuration"
            className="recipient-modal-close"
            type="button"
            onClick={onClose}
          >
            <X size={18} />
          </button>
        </header>

        <p className="recipient-email-draft-note">
          Add email addresses to this company, then select them for a recipient.
          Only selected addresses can receive reminder emails.
        </p>

        {companiesLoading && (
          <div className="recipient-inline-note" role="status">Loading companies...</div>
        )}
        {companiesError && (
          <div className="recipient-page-alert" role="alert">{companiesError}</div>
        )}
        {!companiesLoading && !companiesError && companies.length === 0 && (
          <div className="recipient-empty-state">
            <strong>No companies available</strong>
            <p>Add a company before configuring email addresses.</p>
          </div>
        )}

        {!companiesLoading && !companiesError && companies.length > 0 && (
          <>
            <div className="recipient-field recipient-email-company-field">
              <label htmlFor="emailConfigCompany">Company</label>
              <select
                id="emailConfigCompany"
                value={companyId}
                onChange={event => {
                  setCompanyId(event.target.value);
                  setNewAddress("");
                  setEditingAddressId("");
                  setEditingAddress("");
                  setError("");
                }}
              >
                {companies.map(company => (
                  <option key={company.id} value={company.id}>
                    {company.company_name}
                  </option>
                ))}
              </select>
            </div>

            <form className="recipient-email-add-form" onSubmit={handleAddAddress}>
              <div className="recipient-field">
                <label htmlFor="newCompanyEmail">Add email address</label>
                <input
                  autoComplete="email"
                  disabled={!companyId || saving}
                  id="newCompanyEmail"
                  placeholder="name@company.com"
                  type="email"
                  value={newAddress}
                  onChange={event => setNewAddress(event.target.value)}
                />
              </div>
              <button
                className="recipient-button recipient-button-primary"
                disabled={!companyId || saving}
                type="submit"
              >
                <Plus size={17} />
                Add Address
              </button>
            </form>

            {(addressesError || error) && (
              <p className="recipient-field-error" role="alert">
                {addressesError || error}{" "}
                {addressesError && (
                  <button
                    type="button"
                    onClick={() => setAddressReloadKey(value => value + 1)}
                  >
                    Retry
                  </button>
                )}
              </p>
            )}

            <div className="recipient-email-address-list">
              <h3>Configured addresses</h3>
              {addressesLoading ? (
                <div className="recipient-inline-note" role="status">
                  Loading company email addresses...
                </div>
              ) : addressesError ? null : addresses.length === 0 ? (
                <div className="recipient-email-empty">
                  No email addresses are configured for this company yet.
                </div>
              ) : (
                <ul>
                  {addresses.map(address => (
                    <li key={address.id}>
                      {editingAddressId === address.id ? (
                        <form
                          className="recipient-email-edit-form"
                          onSubmit={handleUpdateAddress}
                        >
                          <input
                            autoComplete="email"
                            aria-label={`Edit ${address.emailAddress}`}
                            disabled={saving}
                            type="email"
                            value={editingAddress}
                            onChange={event => setEditingAddress(event.target.value)}
                          />
                          <button
                            aria-label={`Save ${address.emailAddress}`}
                            className="recipient-email-action"
                            disabled={saving}
                            type="submit"
                          >
                            <Check size={15} />
                            <span>Save</span>
                          </button>
                          <button
                            aria-label="Cancel email address edit"
                            className="recipient-email-action"
                            disabled={saving}
                            type="button"
                            onClick={() => {
                              setEditingAddressId("");
                              setEditingAddress("");
                              setError("");
                            }}
                          >
                            <X size={15} />
                            <span>Cancel</span>
                          </button>
                        </form>
                      ) : (
                        <>
                          <span className="recipient-email-address">
                            {address.emailAddress}
                          </span>
                          <span
                            className={`recipient-email-status ${address.isActive ? "is-active" : "is-inactive"}`}
                          >
                            {address.isActive ? "Active" : "Inactive"}
                          </span>
                          <div className="recipient-email-row-actions">
                            <button
                              className="recipient-email-action"
                              disabled={saving}
                              type="button"
                              onClick={() => beginEditAddress(address)}
                            >
                              <Pencil size={14} />
                              <span>Edit</span>
                            </button>
                            {address.isActive ? (
                              <button
                                className="recipient-email-action recipient-email-action-danger"
                                disabled={saving}
                                type="button"
                                onClick={() => handleSetAddressActive(address, false)}
                              >
                                <Trash2 size={15} />
                                <span>Deactivate</span>
                              </button>
                            ) : (
                              <button
                                className="recipient-email-action recipient-email-action-primary"
                                disabled={saving}
                                type="button"
                                onClick={() => handleSetAddressActive(address, true)}
                              >
                                <RotateCcw size={15} />
                                <span>Reactivate</span>
                              </button>
                            )}
                          </div>
                        </>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  ), document.body);
}

export default EmailConfigurationModal;
