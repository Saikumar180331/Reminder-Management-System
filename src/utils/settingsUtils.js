export const SETTINGS_STORAGE_KEY = "rmsSettings";
export const SETTINGS_UPDATED_EVENT = "rms-settings-updated";
export const DEFAULT_ORGANIZATION_NAME = "Reminder Management System";

export function getOrganizationName() {
  try {
    const storedSettings = localStorage.getItem(SETTINGS_STORAGE_KEY);

    if (!storedSettings) {
      return DEFAULT_ORGANIZATION_NAME;
    }

    const settings = JSON.parse(storedSettings);
    const organizationName = settings?.general?.organizationName;

    return typeof organizationName === "string" && organizationName.trim()
      ? organizationName.trim()
      : DEFAULT_ORGANIZATION_NAME;
  } catch (error) {
    console.error("Unable to read organization name setting:", error);
    return DEFAULT_ORGANIZATION_NAME;
  }
}
