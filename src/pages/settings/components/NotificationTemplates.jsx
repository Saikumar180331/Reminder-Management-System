import { useEffect, useRef, useState } from "react";
import { Hash, Mail, MessageSquare, RotateCcw, Save } from "lucide-react";
import {
  getNotificationTemplate,
  getNotificationTemplates,
  saveNotificationTemplate
} from "../../../services/settingsApiService";
import {
  DEFAULT_NOTIFICATION_TEMPLATES,
  validateNotificationTemplate
} from "../../../utils/templateUtils";
import EmailTemplateEditor from "./EmailTemplateEditor";
import PlaceholderList from "./PlaceholderList";
import ResetTemplateModal from "./ResetTemplateModal";
import SlackTemplateEditor from "./SlackTemplateEditor";
import SmsTemplateEditor from "./SmsTemplateEditor";
import TemplatePreview from "./TemplatePreview";
import "../../../styles/notification-templates.css";

const CHANNELS = [
  { id: "email", label: "Email", icon: Mail },
  { id: "sms", label: "SMS", icon: MessageSquare },
  { id: "slack", label: "Slack", icon: Hash }
];

function indexTemplates(loadedTemplates) {
  if (!Array.isArray(loadedTemplates)) {
    throw new Error("Flask returned an invalid notification template list.");
  }
  if (
    loadedTemplates.some(template => !CHANNELS.some(
      channel => channel.id === template?.channel
    )) ||
    new Set(loadedTemplates.map(template => template.channel)).size !== loadedTemplates.length
  ) {
    throw new Error("Flask returned duplicate or unsupported notification channels.");
  }

  const templates = Object.fromEntries(
    loadedTemplates.map(template => [template.channel, template])
  );
  for (const channel of CHANNELS) {
    const template = templates[channel.id];
    if (
      !template ||
      typeof template.name !== "string" ||
      typeof template.body !== "string" ||
      typeof template.enabled !== "boolean" ||
      (channel.id === "email" && typeof template.subject !== "string")
    ) {
      throw new Error(`The saved ${channel.id} template is missing or invalid.`);
    }
    const errors = validateNotificationTemplate(
      channel.id,
      template,
      { allowUnknownPlaceholders: true }
    );
    if (errors.length > 0) {
      throw new Error(`${channel.label} template is invalid: ${errors.join(" ")}`);
    }
  }
  return templates;
}

function NotificationTemplates({ companyName, timeZone }) {
  const [templateState, setTemplateState] = useState({
    templates: null,
    loading: true,
    error: ""
  });
  const [activeChannel, setActiveChannel] = useState("email");
  const [activeField, setActiveField] = useState("body");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [copyFeedback, setCopyFeedback] = useState("");
  const [resetOpen, setResetOpen] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const editorRefs = useRef({
    email: { subject: null, body: null },
    sms: { body: null },
    slack: { body: null }
  });

  const templates = templateState.templates;
  const activeTemplate = templates?.[activeChannel];
  const activeChannelLabel = CHANNELS.find(channel => channel.id === activeChannel)?.label;

  useEffect(() => {
    let active = true;
    async function loadFromServer() {
      setTemplateState(previous => ({
        ...previous,
        loading: true,
        error: ""
      }));
      try {
        const loadedTemplates = indexTemplates(await getNotificationTemplates());
        if (active) {
          setTemplateState({ templates: loadedTemplates, loading: false, error: "" });
        }
      } catch (loadError) {
        if (active) {
          setTemplateState({
            templates: null,
            loading: false,
            error: loadError instanceof Error
              ? loadError.message
              : "Could not load notification templates."
          });
        }
      }
    }
    loadFromServer();
    return () => {
      active = false;
    };
  }, [reloadKey]);

  const updateTemplate = nextTemplate => {
    setTemplateState(previous => ({
      ...previous,
      templates: {
        ...previous.templates,
        [activeChannel]: nextTemplate
      }
    }));
    setNotice("");
    setError("");
  };

  const handleInsert = placeholder => {
    const reference = editorRefs.current[activeChannel]?.[activeField];
    const value = activeTemplate[activeField] || "";
    const start = reference?.selectionStart ?? value.length;
    const end = reference?.selectionEnd ?? start;
    const nextValue = `${value.slice(0, start)}${placeholder}${value.slice(end)}`;

    updateTemplate({ ...activeTemplate, [activeField]: nextValue });

    window.requestAnimationFrame(() => {
      if (!reference) {
        return;
      }
      const cursor = start + placeholder.length;
      reference.focus();
      reference.setSelectionRange(cursor, cursor);
    });
  };

  const handleCopy = async placeholder => {
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard access is unavailable in this browser.");
      }
      await navigator.clipboard.writeText(placeholder);
      setCopyFeedback(`${placeholder} copied.`);
    } catch (copyError) {
      console.error("Unable to copy notification placeholder:", copyError);
      setCopyFeedback(copyError instanceof Error ? copyError.message : "Unable to copy placeholder.");
    }
  };

  const handleSave = async () => {
    const validationErrors = validateNotificationTemplate(
      activeChannel,
      activeTemplate,
      { allowUnknownPlaceholders: true }
    );
    if (validationErrors.length > 0) {
      setError(validationErrors.join(" "));
      setNotice("");
      return;
    }

    setIsSaving(true);
    try {
      const savedTemplate = await saveNotificationTemplate(
        activeChannel,
        activeTemplate
      );
      setTemplateState(previous => ({
        ...previous,
        templates: {
          ...previous.templates,
          [activeChannel]: savedTemplate
        },
        error: ""
      }));
      setError("");
      try {
        const refreshedTemplate = await getNotificationTemplate(activeChannel);
        setTemplateState(previous => ({
          ...previous,
          templates: {
            ...previous.templates,
            [activeChannel]: refreshedTemplate
          }
        }));
        setNotice(`${activeChannelLabel} template saved.`);
      } catch (refreshError) {
        setError("Template saved, but the latest database values could not be reloaded.");
        console.error("Unable to refresh the saved notification template:", refreshError);
        setNotice("");
      }
    } catch (saveError) {
      console.error("Unable to save notification template:", saveError);
      setError(saveError instanceof Error ? saveError.message : "Unable to save this template.");
      setNotice("");
    } finally {
      setIsSaving(false);
    }
  };

  const handleReset = async () => {
    const defaultTemplate = DEFAULT_NOTIFICATION_TEMPLATES[activeChannel];
    setIsSaving(true);
    try {
      const savedTemplate = await saveNotificationTemplate(
        activeChannel,
        defaultTemplate
      );
      setTemplateState(previous => ({
        ...previous,
        templates: {
          ...previous.templates,
          [activeChannel]: savedTemplate
        },
        error: ""
      }));
      setResetOpen(false);
      setError("");
      try {
        const refreshedTemplate = await getNotificationTemplate(activeChannel);
        setTemplateState(previous => ({
          ...previous,
          templates: {
            ...previous.templates,
            [activeChannel]: refreshedTemplate
          }
        }));
        setNotice(`${activeChannelLabel} template reset and saved.`);
      } catch (refreshError) {
        setError("Template reset was saved, but the latest database values could not be reloaded.");
        console.error("Unable to refresh the reset notification template:", refreshError);
        setNotice("");
      }
    } catch (resetError) {
      console.error("Unable to reset notification template:", resetError);
      setError(resetError instanceof Error ? resetError.message : "Unable to reset this template.");
      setNotice("");
    } finally {
      setIsSaving(false);
    }
  };

  const setEditorReference = (field, node) => {
    editorRefs.current[activeChannel][field] = node;
  };

  const renderEditor = () => {
    if (!activeTemplate) {
      return null;
    }
    if (activeChannel === "email") {
      return (
        <EmailTemplateEditor
          bodyRef={node => setEditorReference("body", node)}
          onChange={updateTemplate}
          onFieldFocus={setActiveField}
          subjectRef={node => setEditorReference("subject", node)}
          template={activeTemplate}
        />
      );
    }

    if (activeChannel === "sms") {
      return (
        <SmsTemplateEditor
          bodyRef={node => setEditorReference("body", node)}
          onChange={updateTemplate}
          onFieldFocus={setActiveField}
          template={activeTemplate}
        />
      );
    }

    return (
      <SlackTemplateEditor
        bodyRef={node => setEditorReference("body", node)}
        onChange={updateTemplate}
        onFieldFocus={setActiveField}
        template={activeTemplate}
      />
    );
  };

  if (templateState.loading) {
    return <p role="status">Loading notification templates...</p>;
  }

  if (templateState.error || !activeTemplate) {
    return (
      <section className="notification-template-section" aria-labelledby="notification-template-section-title">
        <h3 id="notification-template-section-title">Notification Templates</h3>
        <div className="notification-template-alert" role="alert">
          {templateState.error || "The selected template is unavailable."}
        </div>
        <button
          className="notification-template-button notification-template-button-secondary"
          onClick={() => setReloadKey(value => value + 1)}
          type="button"
        >
          Retry loading templates
        </button>
      </section>
    );
  }

  return (
    <section className="notification-template-section" aria-labelledby="notification-template-section-title">
      <div className="notification-template-section-heading">
        <div>
          <span className="notification-template-eyebrow">Notification Settings</span>
          <h3 id="notification-template-section-title">Notification Templates</h3>
          <p>Manage saved Email, SMS, and Slack templates. Saving does not send notifications.</p>
        </div>
      </div>

      <div className="notification-template-tabs" role="tablist" aria-label="Notification template channels">
        {CHANNELS.map(channel => {
          const Icon = channel.icon;
          return (
            <button
              aria-selected={activeChannel === channel.id}
              className={`notification-template-tab ${activeChannel === channel.id ? "is-active" : ""}`}
              id={`notification-template-tab-${channel.id}`}
              key={channel.id}
              onClick={() => {
                setActiveChannel(channel.id);
                setActiveField("body");
                setNotice("");
                setError("");
                setCopyFeedback("");
              }}
              disabled={isSaving}
              role="tab"
              type="button"
            >
              <Icon size={17} />
              <span>{channel.label}</span>
              <span className={`notification-template-status ${templates[channel.id].enabled ? "is-enabled" : "is-disabled"}`}>
                {templates[channel.id].enabled ? "Enabled" : "Disabled"}
              </span>
            </button>
          );
        })}
      </div>

      {templateState.error && (
        <div className="notification-template-alert" role="alert">{templateState.error}</div>
      )}
      {error && <div className="notification-template-alert" role="alert">{error}</div>}
      {notice && <div className="notification-template-feedback" role="status">{notice}</div>}

      <div
        aria-labelledby={`notification-template-tab-${activeChannel}`}
        className="notification-template-workspace"
        role="tabpanel"
      >
        <div className="notification-template-editor-column">
          {renderEditor()}
          <div className="notification-template-actions">
            <button className="notification-template-button notification-template-button-primary" disabled={isSaving} onClick={handleSave} type="button">
              <Save size={16} /> {isSaving ? "Saving..." : "Save Template"}
            </button>
            <button className="notification-template-button notification-template-button-secondary" disabled={isSaving} onClick={() => setResetOpen(true)} type="button">
              <RotateCcw size={16} /> Reset to Default
            </button>
          </div>
        </div>
        <PlaceholderList
          channel={activeChannel}
          feedback={copyFeedback}
          onCopy={handleCopy}
          onInsert={handleInsert}
        />
      </div>

      <TemplatePreview
        channel={activeChannel}
        companyName={companyName}
        template={activeTemplate}
        timeZone={timeZone}
      />

      <ResetTemplateModal
        onCancel={() => setResetOpen(false)}
        onConfirm={handleReset}
        open={resetOpen}
        templateName={activeTemplate.name}
      />
    </section>
  );
}

export default NotificationTemplates;
