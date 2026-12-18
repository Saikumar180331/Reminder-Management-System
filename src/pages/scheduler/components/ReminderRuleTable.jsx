import { Eye, ToggleLeft, ToggleRight } from "lucide-react";
import { formatRuleInterval } from "../../../services/schedulerService";

function ReminderRuleTable({ rules, onView, onToggle }) {
  return (
    <div className="scheduler-table-scroll">
      <table className="scheduler-table">
        <thead>
          <tr><th>Rule</th><th>Interval</th><th>Status</th><th>Actions</th></tr>
        </thead>
        <tbody>
          {rules.length ? rules.map(rule => (
            <tr key={rule.id}>
              <td><strong>{rule.name}</strong></td>
              <td>{formatRuleInterval(rule)}</td>
              <td>
                <span className={`scheduler-badge ${rule.enabled ? "scheduler-badge-success" : "scheduler-badge-muted"}`}>
                  {rule.enabled ? "Enabled" : "Disabled"}
                </span>
              </td>
              <td>
                <div className="scheduler-row-actions">
                  <button aria-label={`View ${rule.name}`} title="View" type="button" onClick={() => onView(rule)}><Eye size={16} /></button>
                  <button aria-label={`${rule.enabled ? "Disable" : "Enable"} ${rule.name}`} title={rule.enabled ? "Disable" : "Enable"} type="button" onClick={() => onToggle(rule)}>{rule.enabled ? <ToggleRight size={17} /> : <ToggleLeft size={17} />}</button>
                </div>
              </td>
            </tr>
          )) : (
            <tr><td className="scheduler-empty-cell" colSpan="4">No reminder rules. Add a rule to schedule reminders.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export default ReminderRuleTable;
