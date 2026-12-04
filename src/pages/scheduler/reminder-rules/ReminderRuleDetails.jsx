import { useEffect, useState } from "react";
import { ArrowLeft, Pencil } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import {
  formatRuleInterval,
  getReminderRule
} from "../../../services/schedulerService";

function ReminderRuleDetails() {
  const { id } = useParams();
  const [rule, setRule] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    getReminderRule(id)
      .then(setRule)
      .catch(requestError => setError(requestError.message || "Unable to load reminder rule."))
      .finally(() => setLoading(false));
  }, [id]);

  if (loading) {
    return <section className="scheduler-page" role="status">Loading reminder rule...</section>;
  }
  if (!rule) {
    return (
      <section className="scheduler-page">
        <div className="scheduler-empty-state">
          <h2>Reminder rule not found</h2>
          {error && <p role="alert">{error}</p>}
          <Link to="/scheduler/reminder-rules">Back to Rules</Link>
        </div>
      </section>
    );
  }

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div><h2>{rule.name}</h2><p>Reminder rule details from Settings.</p></div>
        <div className="scheduler-header-actions">
          <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/reminder-rules">
            <ArrowLeft size={17} /> Back
          </Link>
          <Link className="scheduler-button scheduler-button-primary" to={`/scheduler/reminder-rules/edit/${rule.id}`}>
            <Pencil size={16} /> Edit Rule
          </Link>
        </div>
      </div>
      <div className="scheduler-panel scheduler-detail-grid">
        <div><span>Rule Code</span><strong>{rule.ruleCode}</strong></div>
        <div><span>Rule Name</span><strong>{rule.name}</strong></div>
        <div><span>Interval</span><strong>{formatRuleInterval(rule)}</strong></div>
        <div><span>Interval Type</span><strong>{rule.intervalUnit === "months" ? "Calendar months" : "Days"}</strong></div>
        <div><span>Interval Value</span><strong>{rule.intervalValue}</strong></div>
        <div><span>Status</span><strong>{rule.enabled ? "Enabled" : "Disabled"}</strong></div>
      </div>
    </section>
  );
}

export default ReminderRuleDetails;
