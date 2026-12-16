const COMPANY_EMAILS_STORAGE_KEY = "rms_company_email_addresses";
const RECIPIENT_EMAIL_SELECTIONS_STORAGE_KEY = "rms_recipient_email_selections";

export function isValidEmailAddress(address) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(String(address || "").trim());
}

function readStorageObject(storageKey, label) {
  const savedData = localStorage.getItem(storageKey);

  if (!savedData) {
    return {};
  }

  const data = JSON.parse(savedData);
  if (!data || typeof data !== "object" || Array.isArray(data)) {
    throw new Error(`Saved ${label} are not valid.`);
  }

  return data;
}

export function getCompanyEmailAddresses(companyId) {
  if (!companyId) {
    return [];
  }

  const addresses = readStorageObject(
    COMPANY_EMAILS_STORAGE_KEY,
    "company email addresses"
  )[String(companyId)] || [];
  if (!Array.isArray(addresses) || addresses.some(address => typeof address !== "string")) {
    throw new Error("Saved company email addresses are not valid.");
  }

  return addresses;
}

export function saveCompanyEmailAddresses(companyId, addresses) {
  if (!companyId || !Array.isArray(addresses)) {
    throw new Error("A company and an email address list are required.");
  }

  const configuredAddresses = readStorageObject(
    COMPANY_EMAILS_STORAGE_KEY,
    "company email addresses"
  );
  configuredAddresses[String(companyId)] = addresses;
  localStorage.setItem(
    COMPANY_EMAILS_STORAGE_KEY,
    JSON.stringify(configuredAddresses)
  );
}

function getSelectionKey(formKey, companyId) {
  return JSON.stringify([String(formKey), String(companyId)]);
}

export function getReceivingEmailSelections(formKey, companyId) {
  if (!formKey || !companyId) {
    return [];
  }

  const selections = readStorageObject(
    RECIPIENT_EMAIL_SELECTIONS_STORAGE_KEY,
    "recipient email selections"
  );
  const addresses = selections[getSelectionKey(formKey, companyId)] || [];

  if (!Array.isArray(addresses) || addresses.some(address => typeof address !== "string")) {
    throw new Error("Saved recipient email selections are not valid.");
  }

  return addresses;
}

export function saveReceivingEmailSelections(formKey, companyId, addresses) {
  if (!formKey || !companyId || !Array.isArray(addresses)) {
    throw new Error("A form, company, and email selection are required.");
  }

  const selections = readStorageObject(
    RECIPIENT_EMAIL_SELECTIONS_STORAGE_KEY,
    "recipient email selections"
  );
  selections[getSelectionKey(formKey, companyId)] = addresses;
  localStorage.setItem(
    RECIPIENT_EMAIL_SELECTIONS_STORAGE_KEY,
    JSON.stringify(selections)
  );
}
