export function getActiveCompanyEmailSelection(
  selection,
  companyId,
  availableAddresses
) {
  const normalizedCompanyId = String(companyId || "");
  if (
    !normalizedCompanyId ||
    String(selection?.companyId || "") !== normalizedCompanyId ||
    !Array.isArray(selection?.ids)
  ) {
    return [];
  }

  const activeAddressIds = new Set(
    availableAddresses
      .filter(address => address.isActive)
      .map(address => String(address.id))
  );
  return [...new Set(selection.ids.map(String))]
    .filter(id => activeAddressIds.has(id));
}

export function getAvailableOrSavedCompanyEmailSelection(
  selection,
  companyId,
  availableAddresses,
  savedEmailIds = []
) {
  const normalizedCompanyId = String(companyId || "");
  if (
    !normalizedCompanyId ||
    String(selection?.companyId || "") !== normalizedCompanyId ||
    !Array.isArray(selection?.ids)
  ) {
    return [];
  }

  const selectableIds = new Set(
    availableAddresses
      .filter(address => address.isActive)
      .map(address => String(address.id))
  );
  for (const id of savedEmailIds) {
    selectableIds.add(String(id));
  }

  return [...new Set(selection.ids.map(String))]
    .filter(id => selectableIds.has(id));
}

export function updateCompanyEmailSelection(
  selection,
  companyId,
  emailId,
  selected
) {
  const normalizedCompanyId = String(companyId || "");
  const currentIds = String(selection?.companyId || "") === normalizedCompanyId
    ? selection.ids.map(String)
    : [];
  const normalizedEmailId = String(emailId);
  const ids = selected
    ? [...new Set([...currentIds, normalizedEmailId])]
    : currentIds.filter(id => id !== normalizedEmailId);

  return { companyId: normalizedCompanyId, ids };
}

export function resetCompanyEmailSelection(companyId) {
  return {
    companyId: String(companyId || ""),
    ids: []
  };
}
