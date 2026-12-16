import { useEffect, useMemo, useState } from "react";
import { Mail, Plus, Trash2, X } from "lucide-react";
import { createPortal } from "react-dom";
import { getCompanies } from "../../../services/recipientApiService";
import {
  getCompanyEmailAddresses,
  isValidEmailAddress,
  saveCompanyEmailAddresses
} from "../../../services/companyEmailDraftService";

function EmailConfigurationModal({
  initialCompanyId = "",
  onAddressesChanged,
  onClose
}) {
  const [companies, setCompanies] = useState([]);
  const [companiesLoading, setCompaniesLoading] = useState(true);
  const [companiesError, setCompaniesError] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [addressOverride, setAddressOverride] = useState(null);
  const [newAddress, setNewAddress] = useState("");
  const [error, setError] = useState("");
  const { savedAddresses, draftError } = useMemo(() => {
    try {
      return {
        savedAddresses: getCompanyEmailAddresses(companyId),
        draftError: ""
      };
    } catch (loadError) {
      return {
        savedAddresses: [],
        draftError: loadError instanceof Error
          ? loadError.message
          : "Unable to load email address drafts."
      };
    }
  }, [companyId]);
  const addresses = addressOverride?.companyId === companyId
    ? addressOverride.addresses
    : savedAddresses;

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
    const closeOnEscape = event => {
      if (event.key === "Escape") {
        onClose();
      }
    };

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [onClose]);

  const handleAddAddress = event => {
    event.preventDefault();
    const address = newAddress.trim().toLowerCase();

    if (!isValidEmailAddress(address)) {
      setError("Enter a valid email address.");
      return;
    }
    if (addresses.some(existing => existing.toLowerCase() === address)) {
      setError("This email address is already configured for the selected company.");
      return;
    }

    const updatedAddresses = [...addresses, address];
    try {
      saveCompanyEmailAddresses(companyId, updatedAddresses);
      setAddressOverride({ companyId, addresses: updatedAddresses });
      onAddressesChanged?.(companyId, updatedAddresses);
      setNewAddress("");
      setError("");
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : "Unable to save the local email configuration."
      );
    }
  };

  const handleDeleteAddress = address => {
    if (!window.confirm(`Delete ${address} from this company email configuration?`)) {
      return;
    }

    const updatedAddresses = addresses.filter(existing => existing !== address);
    try {
      saveCompanyEmailAddresses(companyId, updatedAddresses);
      setAddressOverride({ companyId, addresses: updatedAddresses });
      onAddressesChanged?.(companyId, updatedAddresses);
      setError("");
    } catch (saveError) {
      setError(
        saveError instanceof Error
          ? saveError.message
          : "Unable to update the local email configuration."
      );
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
          Addresses are stored in this browser only. They are not saved to the server
          or used for email delivery; backend support is needed for shared company lists.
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
                  id="newCompanyEmail"
                  placeholder="name@company.com"
                  type="email"
                  value={newAddress}
                  onChange={event => setNewAddress(event.target.value)}
                />
              </div>
              <button
                className="recipient-button recipient-button-primary"
                type="submit"
              >
                <Plus size={17} />
                Add Address
              </button>
            </form>

            {(draftError || error) && (
              <p className="recipient-field-error" role="alert">{draftError || error}</p>
            )}

            <div className="recipient-email-address-list">
              <h3>Configured addresses</h3>
              {addresses.length === 0 ? (
                <div className="recipient-email-empty">
                  No email addresses are configured for this company yet.
                </div>
              ) : (
                <ul>
                  {addresses.map(address => (
                    <li key={address}>
                      <span className="recipient-email-address">{address}</span>
                      <button
                        aria-label={`Delete ${address}`}
                        className="recipient-email-delete"
                        type="button"
                        onClick={() => handleDeleteAddress(address)}
                      >
                        <Trash2 size={16} />
                        <span>Delete</span>
                      </button>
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
