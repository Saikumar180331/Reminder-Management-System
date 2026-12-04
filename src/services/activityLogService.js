import { apiFetch } from "./apiClient";

function mapRecord(record) {
  return {
    id: record.id,
    category: record.category,
    activity: record.action,
    description: record.description,
    createdAt: record.created_at_ms,
    user: record.performed_by,
    employeeName: record.employee_name,
    employeeEmail: record.employee_email,
    itemId: record.item_id,
    itemName: record.item_name,
    recipientName: record.recipient_name,
    recipientEmail: record.recipient_email,
    channel: record.channel,
    notificationStatus: record.notification_status,
    failureReason: record.failure_reason,
    entityType: record.entity_type,
    entityId: record.entity_id,
    details: record.details || {},
    attempts: record.attempts || []
  };
}

function createQuery(filters = {}) {
  const query = new URLSearchParams();
  const values = {
    search: filters.search?.trim(),
    category: filters.category,
    action: filters.action,
    start_date: filters.startDate,
    end_date: filters.endDate
  };

  for (const [key, value] of Object.entries(values)) {
    if (value) {
      query.set(key, value);
    }
  }

  return query;
}

async function parseResponse(response) {
  const result = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(
      result?.message || `Activity Log request failed (HTTP ${response.status}).`
    );
  }
  return result;
}

export async function getActivityLogFilters({ signal } = {}) {
  const response = await apiFetch("/api/activity-logs/filters", { signal });
  return parseResponse(response);
}

export async function getActivityLogs(filters = {}, { signal } = {}) {
  const query = createQuery(filters);
  query.set("page", String(filters.page || 1));
  query.set("page_size", String(filters.pageSize || 10));

  const response = await apiFetch(`/api/activity-logs?${query.toString()}`, {
    signal
  });
  const result = await parseResponse(response);

  return {
    records: result.records.map(mapRecord),
    total: result.pagination.total,
    totalRecords: result.pagination.total_records,
    totalPages: result.pagination.total_pages
  };
}

export async function getActivityLog(recordId, { signal } = {}) {
  const response = await apiFetch(
    `/api/activity-logs/${encodeURIComponent(recordId)}`,
    { signal }
  );
  const result = await parseResponse(response);
  return mapRecord(result.record);
}

export async function exportActivityLogs(filters = {}) {
  const query = createQuery(filters);
  const response = await apiFetch(
    `/api/activity-logs/export?${query.toString()}`
  );
  const result = await parseResponse(response);
  return result.records.map(mapRecord);
}

export async function resetActivityLogs() {
  const response = await apiFetch("/api/activity-logs", {
    method: "DELETE"
  });
  return parseResponse(response);
}
