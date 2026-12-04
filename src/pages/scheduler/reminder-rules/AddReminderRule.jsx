import { useState } from "react";
import { ArrowLeft } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import { addReminderRule } from "../../../services/schedulerService";
import ReminderRuleForm from "../components/ReminderRuleForm";

function AddReminderRule() {
  const navigate = useNavigate();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async values => {
    setSaving(true);
    setError("");

    try {
      await addReminderRule(values);
      navigate("/scheduler/reminder-rules", { state: { message: `${values.name} added.` } });
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : "Unable to add reminder rule.");
      setSaving(false);
    }
  };

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div><h2>Add Reminder Rule</h2><p>Choose an interval that should trigger before an item expires.</p></div>
        <Link className="scheduler-button scheduler-button-secondary" to="/scheduler/reminder-rules"><ArrowLeft size={17} /> Back to Rules</Link>
      </div>
      {error && <div className="scheduler-alert" role="alert">{error}</div>}
      <div className="scheduler-panel"><ReminderRuleForm onCancel={() => navigate("/scheduler/reminder-rules")} onSubmit={handleSubmit} saving={saving} /></div>
    </section>
  );
}

export default AddReminderRule;
