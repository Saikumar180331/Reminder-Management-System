import { Eye } from "lucide-react";
import { formatRuleInterval } from "../../../services/schedulerService";

function ReminderRuleTable({ rules, onView }) {
  return (
    <div className="scheduler-table-scroll">
      <table className="scheduler-table">
        <thead>
          <tr><th>Rule</th><th>Interval</th><th>Actions</th></tr>
        </thead>
        <tbody>
          {rules.length ? rules.map(rule => (
            <tr key={rule.id}>
              <td><strong>{rule.name}</strong></td>
              <td>{formatRuleInterval(rule)}</td>
              <td>
                <div className="scheduler-row-actions">
                  <button aria-label={`View ${rule.name}`} title="View" type="button" onClick={() => onView(rule)}><Eye size={16} /></button>
                </div>
              </td>
            </tr>
          )) : (
            <tr><td className="scheduler-empty-cell" colSpan="3">No reminder rules are available.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  );
}

export default ReminderRuleTable;
