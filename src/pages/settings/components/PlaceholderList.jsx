import { Clipboard, MousePointer2 } from "lucide-react";
import { SUPPORTED_TEMPLATE_PLACEHOLDERS } from "../../../utils/templateUtils";

function PlaceholderList({ onCopy, onInsert, feedback, channel }) {
  const settingsPlaceholders = SUPPORTED_TEMPLATE_PLACEHOLDERS.filter(
    variable => variable.key !== "employee_email" &&
      !(channel === "slack" && variable.key === "employee_name")
  );

  return (
    <aside className="notification-template-placeholders" aria-labelledby="notification-template-placeholders-title">
      <div className="notification-template-subheading">
        <div>
          <h4 id="notification-template-placeholders-title">Available Variables</h4>
          <p>Click a variable to insert it at the active cursor, or copy it.</p>
        </div>
      </div>
      <div className="notification-template-variable-list">
        {settingsPlaceholders.map(variable => (
          <div className="notification-template-variable" key={variable.key}>
            <button
              className="notification-template-variable-insert"
              onClick={() => onInsert(variable.placeholder)}
              title={`Insert ${variable.placeholder} in the active field`}
              type="button"
            >
              <MousePointer2 size={15} />
              <code>{variable.placeholder}</code>
            </button>
            <p>{variable.description}</p>
            <span>Source: {variable.source}</span>
            <button
              aria-label={`Copy ${variable.placeholder}`}
              className="notification-template-copy-button"
              onClick={() => onCopy(variable.placeholder)}
              type="button"
            >
              <Clipboard size={14} /> Copy
            </button>
          </div>
        ))}
      </div>
      {feedback && <p className="notification-template-copy-feedback" role="status">{feedback}</p>}
    </aside>
  );
}

export default PlaceholderList;
