export const ITEM_REMINDER_RULES = [
  { code: "6_MONTHS", label: "6 Months Before" },
  { code: "5_MONTHS", label: "5 Months Before" },
  { code: "4_MONTHS", label: "4 Months Before" },
  { code: "3_MONTHS", label: "3 Months Before" },
  { code: "2_MONTHS", label: "2 Months Before" },
  { code: "1_MONTH", label: "1 Month Before" },
  { code: "DAILY", label: "Daily Reminder" },
  { code: "EXPIRY_DAY", label: "On Expiry Date" }
];

export function recipientLabel(recipient) {
  const identity = recipient.employeeName || recipient.email || "Company recipient";
  const destinations = [
    recipient.channels?.email ? "Email" : "",
    recipient.channels?.slack ? "Slack" : ""
  ].filter(Boolean);
  return destinations.length
    ? `${identity} (${destinations.join(", ")})`
    : identity;
}
