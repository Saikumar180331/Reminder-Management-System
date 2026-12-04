function SlackTemplateEditor({ template, onChange, bodyRef, onFieldFocus }) {
  const update = event => {
    const { name, value } = event.target;
    onChange({ ...template, [name]: value });
  };

  return (
    <div className="notification-template-editor">
      <div className="notification-template-field">
        <label htmlFor="notification-template-slack-name">Template name</label>
        <input
          id="notification-template-slack-name"
          maxLength={100}
          name="name"
          value={template.name}
          onChange={update}
        />
      </div>
      <label className="notification-template-toggle">
        <span>
          <strong>Slack template</strong>
          <small>{template.enabled ? "Enabled for this channel" : "Disabled for this channel"}</small>
        </span>
        <input
          checked={template.enabled}
          onChange={event => onChange({ ...template, enabled: event.target.checked })}
          type="checkbox"
        />
      </label>
      <div className="notification-template-field">
        <label htmlFor="notification-template-slack-body">Message body</label>
        <textarea
          id="notification-template-slack-body"
          name="body"
          onFocus={() => onFieldFocus("body")}
          placeholder="Write the Slack message"
          ref={bodyRef}
          rows={12}
          value={template.body}
          onChange={update}
        />
      </div>
    </div>
  );
}

export default SlackTemplateEditor;
