export const RECIPIENTS_STORAGE_KEY = "rms_recipients";

function readRecipients() {
  const savedRecipients = localStorage.getItem(RECIPIENTS_STORAGE_KEY);

  if (!savedRecipients) {
    return [];
  }

  const recipients = JSON.parse(savedRecipients);

  if (!Array.isArray(recipients)) {
    throw new Error("Saved recipient data is not a valid list.");
  }

  return recipients;
}

function writeRecipients(recipients) {
  localStorage.setItem(
    RECIPIENTS_STORAGE_KEY,
    JSON.stringify(recipients)
  );
}

function assertUniqueEmployee(recipients, employeeId, exceptId) {
  const duplicate = recipients.some(recipient =>
    String(recipient.employeeId) === String(employeeId) &&
    String(recipient.id) !== String(exceptId || "")
  );

  if (duplicate) {
    throw new Error("This employee already has a recipient assignment.");
  }
}

export function getRecipients() {
  return readRecipients();
}

export function getRecipientById(id) {
  return readRecipients().find(
    recipient => String(recipient.id) === String(id)
  ) || null;
}

export function isEmployeeInactive(employee) {
  if (!employee) {
    return false;
  }

  const status = String(employee.status || "").toLowerCase();

  return (
    status === "inactive" ||
    status === "deactivated" ||
    employee.active === false ||
    employee.is_active === false
  );
}

export function getRecipientStatus(recipient, employee) {
  return isEmployeeInactive(employee) ? "Inactive" : recipient.status;
}

export function createRecipient(values) {
  const recipients = readRecipients();
  assertUniqueEmployee(recipients, values.employeeId);

  const createdAt = new Date().toISOString();
  const id = `RCP-${Date.now().toString(36).toUpperCase()}-${Math.random()
    .toString(36)
    .slice(2, 7)
    .toUpperCase()}`;
  const recipient = {
    ...values,
    id,
    recipientId: id,
    employeeId: String(values.employeeId),
    channels: {
      email: Boolean(values.channels?.email),
      sms: Boolean(values.channels?.sms),
      slack: Boolean(values.channels?.slack)
    },
    status: isEmployeeInactive(values.employee) ? "Inactive" : values.status,
    createdAt
  };

  delete recipient.employee;
  writeRecipients([recipient, ...recipients]);

  return recipient;
}

export function updateRecipient(id, values) {
  const recipients = readRecipients();
  const existingRecipient = recipients.find(
    recipient => String(recipient.id) === String(id)
  );

  if (!existingRecipient) {
    throw new Error("Recipient not found.");
  }

  assertUniqueEmployee(recipients, values.employeeId, id);

  const updatedRecipient = {
    ...existingRecipient,
    ...values,
    id: existingRecipient.id,
    recipientId: existingRecipient.recipientId,
    employeeId: String(values.employeeId),
    channels: {
      email: Boolean(
        values.channels?.email ?? existingRecipient.channels?.email
      ),
      sms: Boolean(
        values.channels?.sms ?? existingRecipient.channels?.sms
      ),
      slack: Boolean(
        values.channels?.slack ?? existingRecipient.channels?.slack
      )
    },
    status: isEmployeeInactive(values.employee)
      ? "Inactive"
      : values.status,
    createdAt: existingRecipient.createdAt,
    updatedAt: new Date().toISOString()
  };

  delete updatedRecipient.employee;

  writeRecipients(recipients.map(recipient =>
    String(recipient.id) === String(id) ? updatedRecipient : recipient
  ));

  return updatedRecipient;
}

export function deleteRecipient(id) {
  const recipients = readRecipients();
  const remainingRecipients = recipients.filter(
    recipient => String(recipient.id) !== String(id)
  );

  if (remainingRecipients.length === recipients.length) {
    return false;
  }

  writeRecipients(remainingRecipients);
  return true;
}
