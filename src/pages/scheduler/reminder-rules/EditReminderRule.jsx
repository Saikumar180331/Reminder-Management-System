import { useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  getReminderRule,
  updateReminderRule
} from "../../../services/schedulerService";
import ReminderRuleForm from "../components/ReminderRuleForm";

function EditReminderRule() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [rule, setRule] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getReminderRule(id)
      .then(setRule)
      .catch(requestError => setError(requestError.message || "Unable to load reminder rule."))
      .finally(() => setLoading(false));
  }, [id]);

  const handleSubmit = async values => {
    setSaving(true);
    setError("");
    try {
      await updateReminderRule(id, values);
      navigate("/scheduler/reminder-rules", { state: { message: `${values.name} updated.` } });
    } catch (saveError) {
      setError(saveError.message || "Unable to update reminder rule.");
      setSaving(false);
    }
  };

  if (loading) {
    return <section className="scheduler-page" role="status">Loading reminder rule...</section>;
  }
  if (!rule) {
    return <RuleNotFound error={error} />;
  }

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div><h2>Edit Reminder Rule</h2><p>Update the database rule interval or enabled state.</p></div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/reminder-rules">
          <ArrowLeft size={17} /> Back to Rules
        </Link>
      </div>
      {error && <div className="scheduler-alert" role="alert">{error}</div>}
      <div className="scheduler-panel">
        <ReminderRuleForm
          initialRule={rule}
          onCancel={() => navigate("/scheduler/reminder-rules")}
          onSubmit={handleSubmit}
          saving={saving}
        />
      </div>
    </section>
  );
}

function RuleNotFound({ error }) {
  return (
    <section className="scheduler-page">
      <div className="scheduler-empty-state">
        <h2>Reminder rule not found</h2>
        {error && <p role="alert">{error}</p>}
        <p>This rule may have been removed.</p>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/reminder-rules">
          Back to Rules
        </Link>
      </div>
    </section>
  );
}

export default EditReminderRule;
