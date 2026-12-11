import { useEffect, useState } from "react";
import { ArrowLeft, Pencil } from "lucide-react";
import { useNavigate, useParams } from "react-router-dom";
import RecipientForm from "./components/RecipientForm";
import Toast from "./components/Toast";
import {
  getAvailableEmployees,
  getRecipientById,
  updateRecipient
} from "../../services/recipientApiService";
import "../../styles/recipients.css";

function EditRecipient() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [loadedEditor, setLoadedEditor] = useState(null);
  const [employees, setEmployees] = useState([]);
  const [employeeLoadError, setEmployeeLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState(null);

  const loadAvailableEmployees = async () => {
    try {
      setEmployees(await getAvailableEmployees());
      setEmployeeLoadError("");
    } catch (error) {
      console.error("Unable to load available employees:", error);
      setEmployeeLoadError(
        error instanceof Error
          ? error.message
          : "Unable to load available employees."
      );
    }
  };

  useEffect(() => {
    let isMounted = true;
    getAvailableEmployees()
      .then(result => {
        if (isMounted) {
          setEmployees(result);
          setEmployeeLoadError("");
        }
      })
      .catch(error => {
        console.error("Unable to load available employees:", error);
        if (isMounted) {
          setEmployeeLoadError(
            error instanceof Error
              ? error.message
              : "Unable to load available employees."
          );
        }
      });

    return () => {
      isMounted = false;
    };
  }, []);

  useEffect(() => {
    let isMounted = true;

    getRecipientById(id)
      .then(result => {
        if (isMounted) {
          setLoadedEditor({ id, recipient: result, error: "" });
        }
      })
      .catch(error => {
        console.error("Unable to load recipient:", error);
        if (isMounted) {
          setLoadedEditor({
            id,
            recipient: null,
            error: error instanceof Error
              ? error.message
              : "Unable to load recipient."
          });
        }
      });

    return () => {
      isMounted = false;
    };
  }, [id]);

  const loading = loadedEditor?.id !== id;
  const recipient = loading ? null : loadedEditor.recipient;
  const loadError = loading ? "" : loadedEditor.error;
  const formEmployees = recipient?.employeeId
    ? [
      ...employees.filter(
        employee => String(employee.id) !== recipient.employeeId
      ),
      {
        id: recipient.employeeId,
        name: recipient.employeeName,
        email: recipient.employeeEmail,
        phone: recipient.mobileNumber
      }
    ]
    : employees;

  const handleSubmit = async values => {
    setSaving(true);

    try {
      const updatedRecipient = await updateRecipient(id, values);
      const message = `${updatedRecipient.recipientName} was updated.`;

      navigate("/recipients", {
        state: {
          recipientToast: {
            type: "success",
            message
          }
        }
      });
    } catch (error) {
      console.error("Unable to update recipient:", error);
      setToast({
        type: "error",
        message: error instanceof Error ? error.message : "Unable to save recipient."
      });
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <main className="recipients-page recipient-editor-page">
        <div className="recipient-inline-note" role="status">
          Loading recipient...
        </div>
      </main>
    );
  }

  if (!recipient) {
    return (
      <main className="recipients-page recipient-editor-page">
        <div className="recipient-not-found">
          <h1>{loadError ? "Unable to load recipient" : "Recipient not found"}</h1>
          <p role={loadError ? "alert" : undefined}>
            {loadError || "This recipient may have been deleted."}
          </p>
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={() => navigate("/recipients")}
          >
            <ArrowLeft size={17} />
            Back to Recipients
          </button>
        </div>
        <Toast onClose={() => setToast(null)} toast={toast} />
      </main>
    );
  }

  return (
    <main className="recipients-page recipient-editor-page">
      <header className="recipients-page-header">
        <div className="recipient-editor-title">
          <span className="recipient-editor-icon"><Pencil size={22} /></span>
          <div>
            <span className="recipient-eyebrow">Recipients &amp; Channels</span>
            <h1>Edit Recipient</h1>
            <p>Update the company, item, optional employee, and notification settings.</p>
          </div>
        </div>
        <button
          className="recipient-button recipient-button-secondary"
          type="button"
          onClick={() => navigate("/recipients")}
        >
          <ArrowLeft size={17} />
          Back to Recipients
        </button>
      </header>
      {employeeLoadError && (
        <div className="recipient-page-alert" role="alert">
          {employeeLoadError}{" "}
          <button type="button" onClick={loadAvailableEmployees}>Retry</button>
        </div>
      )}
      <RecipientForm
        employees={formEmployees}
        initialRecipient={recipient}
        onCancel={() => navigate("/recipients")}
        onSubmit={handleSubmit}
        saving={saving}
      />
      <Toast onClose={() => setToast(null)} toast={toast} />
    </main>
  );
}

export default EditRecipient;
