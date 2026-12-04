import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import {
  deleteReminderRule,
  setReminderRuleEnabled,
  SCHEDULER_UPDATED_EVENT
} from "../../../services/schedulerService";
import { getReminderRules } from "../../../services/settingsApiService";
import ConfirmationModal from "../components/ConfirmationModal";
import ReminderRuleTable from "../components/ReminderRuleTable";

function ReminderRules() {
  const navigate = useNavigate();
  const location = useLocation();
  const [rules, setRules] = useState([]);
  const [loading, setLoading] = useState(true);
  const [ruleToDelete, setRuleToDelete] = useState(null);
  const [feedback, setFeedback] = useState(() => location.state?.message || "");

  useEffect(() => {
    let active = true;
    const refresh = () => {
      getReminderRules()
        .then(loadedRules => {
          if (active) {
            setRules(loadedRules);
          }
        })
        .catch(requestError => {
          if (active) {
            setFeedback(requestError.message || "Unable to load reminder rules.");
          }
        })
        .finally(() => {
          if (active) {
            setLoading(false);
          }
        });
    };

    refresh();
    window.addEventListener(SCHEDULER_UPDATED_EVENT, refresh);
    return () => {
      active = false;
      window.removeEventListener(SCHEDULER_UPDATED_EVENT, refresh);
    };
  }, []);

  const handleToggle = async rule => {
    try {
      await setReminderRuleEnabled(rule.id, !rule.enabled);
      setRules(await getReminderRules());
      setFeedback(`${rule.name} ${rule.enabled ? "disabled" : "enabled"}.`);
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to update reminder rule.");
    }
  };

  const handleDelete = async () => {
    if (!ruleToDelete) {
      return;
    }
    try {
      await deleteReminderRule(ruleToDelete.id);
      const deletedName = ruleToDelete.name;
      setRuleToDelete(null);
      setRules(await getReminderRules());
      setFeedback(`${deletedName} deleted. Existing reminder history is retained.`);
    } catch (requestError) {
      setFeedback(requestError.message || "Unable to delete reminder rule.");
    }
  };

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div>
          <h2>Reminder Rules</h2>
          <p>Enabled database rules determine safe reminder processing dates.</p>
        </div>
        <Link className="scheduler-button scheduler-button-primary" to="/scheduler/reminder-rules/add">
          <Plus size={17} /> Add Reminder Rule
        </Link>
      </div>
      {feedback && <div className="scheduler-feedback" role="status">{feedback}</div>}
      {loading && <div role="status">Loading reminder rules...</div>}
      <div className="scheduler-panel">
        <ReminderRuleTable
          onDelete={setRuleToDelete}
          onEdit={rule => navigate(`/scheduler/reminder-rules/edit/${rule.id}`)}
          onToggle={handleToggle}
          onView={rule => navigate(`/scheduler/reminder-rules/view/${rule.id}`)}
          rules={rules}
        />
      </div>
      <p className="scheduler-help">
        Month-based intervals use calendar-month arithmetic and clamp month-end dates, including leap years.
      </p>
      <ConfirmationModal
        danger
        message={`Delete “${ruleToDelete?.name || ""}”? Rules referenced by reminder history are protected by the database and cannot be deleted.`}
        onCancel={() => setRuleToDelete(null)}
        onConfirm={handleDelete}
        open={Boolean(ruleToDelete)}
        title="Delete reminder rule?"
        confirmLabel="Delete Rule"
      />
    </section>
  );
}

export default ReminderRules;
