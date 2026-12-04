function SmsTemplateEditor({ template, onChange, bodyRef, onFieldFocus }) {
  const update = event => {
    const { name, value } = event.target;
    onChange({ ...template, [name]: value });
  };

  return (
    <div className="notification-template-editor">
      <div className="notification-template-field">
        <label htmlFor="notification-template-sms-name">Template name</label>
        <input
          id="notification-template-sms-name"
          maxLength={100}
          name="name"
          value={template.name}
          onChange={update}
        />
      </div>
      <label className="notification-template-toggle">
        <span>
          <strong>SMS template</strong>
          <small>{template.enabled ? "Enabled for this channel" : "Disabled for this channel"}</small>
        </span>
        <input
          checked={template.enabled}
          onChange={event => onChange({ ...template, enabled: event.target.checked })}
          type="checkbox"
        />
      </label>
      <div className="notification-template-field">
        <label htmlFor="notification-template-sms-body">Message body</label>
        <textarea
          id="notification-template-sms-body"
          name="body"
          onFocus={() => onFieldFocus("body")}
          placeholder="Write the text message"
          ref={bodyRef}
          rows={8}
          value={template.body}
          onChange={update}
        />
        <small>Keep SMS messages concise. Placeholders remain unchanged in the saved template.</small>
      </div>
    </div>
  );
}

export default SmsTemplateEditor;
