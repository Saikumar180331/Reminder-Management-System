function EmailTemplateEditor({
  template,
  onChange,
  subjectRef,
  bodyRef,
  onFieldFocus
}) {
  const update = event => {
    const { name, value } = event.target;
    onChange({ ...template, [name]: value });
  };

  return (
    <div className="notification-template-editor">
      <div className="notification-template-field">
        <label htmlFor="notification-template-email-name">Template name</label>
        <input
          id="notification-template-email-name"
          maxLength={100}
          name="name"
          value={template.name}
          onChange={update}
        />
      </div>
      <label className="notification-template-toggle">
        <span>
          <strong>Email template</strong>
          <small>{template.enabled ? "Enabled for this channel" : "Disabled for this channel"}</small>
        </span>
        <input
          checked={template.enabled}
          onChange={event => onChange({ ...template, enabled: event.target.checked })}
          type="checkbox"
        />
      </label>
      <div className="notification-template-field">
        <label htmlFor="notification-template-email-subject">Subject</label>
        <input
          id="notification-template-email-subject"
          maxLength={500}
          name="subject"
          onFocus={() => onFieldFocus("subject")}
          placeholder="Enter an email subject"
          ref={subjectRef}
          value={template.subject}
          onChange={update}
        />
      </div>
      <div className="notification-template-field">
        <label htmlFor="notification-template-email-body">Message body</label>
        <textarea
          id="notification-template-email-body"
          name="body"
          onFocus={() => onFieldFocus("body")}
          placeholder="Write the email message"
          ref={bodyRef}
          rows={14}
          value={template.body}
          onChange={update}
        />
      </div>
    </div>
  );
}

export default EmailTemplateEditor;
