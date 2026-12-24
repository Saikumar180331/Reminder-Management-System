import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { SCHEDULER_UPDATED_EVENT } from "../../../services/schedulerService";
import { getReminderRules } from "../../../services/settingsApiService";
import ReminderRuleTable from "../components/ReminderRuleTable";

function ReminderRules() {
  const navigate = useNavigate();
  const [rules, setRules] = useState([]);
  const [loading, setLoading] = useState(true);
  const [feedback, setFeedback] = useState("");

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

  return (
    <section className="scheduler-page">
      <div className="scheduler-page-heading">
        <div>
          <h2>Reminder Rules</h2>
          <p>Canonical rules are available for independent selection on each item.</p>
        </div>
      </div>
      {feedback && <div className="scheduler-feedback" role="status">{feedback}</div>}
      {loading && <div role="status">Loading reminder rules...</div>}
      <div className="scheduler-panel">
        <ReminderRuleTable
          onView={rule => navigate(`/scheduler/reminder-rules/view/${rule.id}`)}
          rules={rules}
        />
      </div>
      <p className="scheduler-help">
        Month-based intervals use calendar-month arithmetic and clamp month-end dates, including leap years.
      </p>
    </section>
  );
}

export default ReminderRules;
