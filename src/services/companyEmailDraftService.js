const STORAGE_KEY = "rms_company_email_addresses_draft";

export function isValidEmailAddress(address) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(String(address || "").trim());
}

function readDrafts() {
  const savedDrafts = sessionStorage.getItem(STORAGE_KEY);

  if (!savedDrafts) {
    return {};
  }

  const drafts = JSON.parse(savedDrafts);
  if (!drafts || typeof drafts !== "object" || Array.isArray(drafts)) {
    throw new Error("Saved company email drafts are not valid.");
  }

  return drafts;
}

export function getCompanyEmailAddresses(companyId) {
  if (!companyId) {
    return [];
  }

  const addresses = readDrafts()[String(companyId)] || [];
  if (!Array.isArray(addresses) || addresses.some(address => typeof address !== "string")) {
    throw new Error("Saved company email addresses are not valid.");
  }

  return addresses;
}

export function saveCompanyEmailAddresses(companyId, addresses) {
  const drafts = readDrafts();
  drafts[String(companyId)] = addresses;
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(drafts));
}
