import { apiFetch } from "./apiClient";

const RECIPIENTS_URL = "/api/recipients";
const COMPANIES_URL = "/api/companies";
const ITEMS_URL = "/api/items";
const COMPANY_EMAILS_URL = "/api/company-emails";

async function request(path, options = {}) {
  const response = await apiFetch(path, {
    ...options,
    credentials: "include"
  });
  const result = await response.json().catch(() => null);

  if (!response.ok) {
    if (response.status === 401) {
      throw new Error(
        "Your session is missing or has expired. Sign in again, then retry."
      );
    }
    if (response.status === 403) {
      throw new Error(
        "You are not authorized to perform this recipient action."
      );
    }
    throw new Error(
      result?.message || `Recipient request failed (HTTP ${response.status}).`
    );
  }

  return result;
}

function mapRecipient(recipient) {
  const companyEmailAddresses = Array.isArray(recipient.company_email_addresses)
    ? recipient.company_email_addresses.map(address => ({
      id: String(address.id),
      emailAddress: address.email_address,
      isActive: Boolean(address.is_active)
    }))
    : [];
  const companyEmailIds = Array.isArray(recipient.company_email_ids)
    ? recipient.company_email_ids.map(String)
    : companyEmailAddresses.map(address => address.id);

  return {
    id: recipient.id,
    recipientId: `RCP-${recipient.id}`,
    employeeId: recipient.employee_id == null ? "" : String(recipient.employee_id),
    employeeName: recipient.employee_name || "",
    recipientName: recipient.company_name || recipient.employee_name || "",
    companyId: recipient.company_id == null ? "" : String(recipient.company_id),
    companyName: recipient.company_name || "",
    itemRecordId: recipient.item_record_id == null
      ? ""
      : String(recipient.item_record_id),
    itemId: recipient.item_id || "",
    itemName: recipient.item_name || "",
    email: recipient.email || "",
    employeeEmail: recipient.employee_email || "",
    companyEmailIds,
    companyEmailAddresses,
    mobileNumber: recipient.employee_phone || "",
    channels: {
      email: Boolean(recipient.email_enabled),
      sms: Boolean(recipient.sms_enabled),
      slack: Boolean(recipient.slack_enabled)
    },
    slackUserId: recipient.slack_user_id || "",
    slackChannel: recipient.slack_channel || "",
    status: recipient.status === "inactive" ? "Inactive" : "Active",
    createdAt: recipient.created_at_ms == null
      ? recipient.created_at
      : Number(recipient.created_at_ms),
    updatedAt: recipient.updated_at
  };
}

function toRecipientPayload(values) {
  const payload = {
    email_enabled: Boolean(values.channels?.email),
    sms_enabled: Boolean(values.channels?.sms),
    slack_enabled: Boolean(values.channels?.slack),
    slack_user_id: values.slackUserId?.trim() || null,
    slack_channel: values.slackChannel?.trim() || null,
    status: String(values.status || "Active").toLowerCase()
  };

  if (Object.prototype.hasOwnProperty.call(values, "companyEmailIds")) {
    payload.company_email_ids = Array.isArray(values.companyEmailIds)
      ? [...new Set(values.companyEmailIds.map(String))]
      : [];
  }

  return payload;
}

function mapCompanyEmailAddress(address) {
  if (
    !address ||
    address.id == null ||
    typeof address.email_address !== "string"
  ) {
    throw new Error("The company email server returned an invalid address.");
  }

  return {
    id: String(address.id),
    companyId: String(address.company_id),
    emailAddress: address.email_address,
    isActive: Boolean(address.is_active)
  };
}

export async function getRecipients(filters = {}) {
  const query = new URLSearchParams();
  for (const field of ["search", "channel", "status"]) {
    if (filters[field]) {
      query.set(field, String(filters[field]).toLowerCase());
    }
  }

  const suffix = query.toString();
  const recipients = await request(
    suffix ? `${RECIPIENTS_URL}?${suffix}` : RECIPIENTS_URL
  );
  if (!Array.isArray(recipients)) {
    throw new Error("The recipient server returned an invalid list.");
  }
  return recipients.map(mapRecipient);
}

export async function getAvailableEmployees() {
  const employees = await request(`${RECIPIENTS_URL}/available-employees`);
  if (!Array.isArray(employees)) {
    throw new Error("The employee server returned an invalid list.");
  }
  return employees;
}

export async function getCompanies() {
  const companies = await request(COMPANIES_URL);
  if (!Array.isArray(companies)) {
    throw new Error("The company server returned an invalid list.");
  }
  return companies;
}

export async function getItemsForCompany(companyId) {
  if (!companyId) {
    return [];
  }

  const query = new URLSearchParams({ company_id: String(companyId) });
  const items = await request(`${ITEMS_URL}?${query.toString()}`);
  if (!Array.isArray(items)) {
    throw new Error("The item server returned an invalid list.");
  }
  return items;
}

export async function getCompanyEmailAddresses(
  companyId,
  { includeInactive = false } = {}
) {
  if (!companyId) {
    return [];
  }

  const query = new URLSearchParams({ company_id: String(companyId) });
  if (includeInactive) {
    query.set("include_inactive", "true");
  }
  const result = await request(`${COMPANY_EMAILS_URL}?${query.toString()}`);
  if (!Array.isArray(result?.email_addresses)) {
    throw new Error("The company email server returned an invalid list.");
  }
  return result.email_addresses.map(mapCompanyEmailAddress);
}

export async function addCompanyEmailAddress(companyId, emailAddress) {
  const result = await request(COMPANY_EMAILS_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      company_id: Number(companyId),
      email_address: emailAddress
    })
  });
  return mapCompanyEmailAddress(result?.email_address);
}

export async function updateCompanyEmailAddress(emailId, emailAddress) {
  const result = await request(
    `${COMPANY_EMAILS_URL}/${encodeURIComponent(emailId)}`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ email_address: emailAddress })
    }
  );
  return mapCompanyEmailAddress(result?.email_address);
}

export async function setCompanyEmailAddressActive(emailId, active) {
  const action = active ? "activate" : "deactivate";
  const result = await request(
    `${COMPANY_EMAILS_URL}/${encodeURIComponent(emailId)}/${action}`,
    { method: "PATCH" }
  );
  return mapCompanyEmailAddress(result?.email_address);
}

export async function getRecipientById(id) {
  const recipient = await request(`${RECIPIENTS_URL}/${encodeURIComponent(id)}`);
  return mapRecipient(recipient);
}

export async function createRecipient(values) {
  const result = await request(RECIPIENTS_URL, {
    method: "POST",
    headers: {
      "Content-Type": "application/json"
    },
    body: JSON.stringify({
      company_id: Number(values.companyId),
      item_record_id: Number(values.itemRecordId),
      employee_id: values.employeeId ? Number(values.employeeId) : null,
      ...toRecipientPayload(values)
    })
  });
  return mapRecipient(result.recipient);
}

export async function updateRecipient(id, values) {
  const result = await request(
    `${RECIPIENTS_URL}/${encodeURIComponent(id)}`,
    {
      method: "PUT",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        company_id: Number(values.companyId),
        item_record_id: Number(values.itemRecordId),
        employee_id: values.employeeId ? Number(values.employeeId) : null,
        ...toRecipientPayload(values)
      })
    }
  );
  return mapRecipient(result.recipient);
}

export async function deleteRecipient(id) {
  return request(`${RECIPIENTS_URL}/${encodeURIComponent(id)}`, {
    method: "DELETE"
  });
}
