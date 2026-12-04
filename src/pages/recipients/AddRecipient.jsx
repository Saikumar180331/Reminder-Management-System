import { useEffect, useState } from "react";
import { ArrowLeft, UserPlus } from "lucide-react";
import { useNavigate } from "react-router-dom";
import RecipientForm from "./components/RecipientForm";
import Toast from "./components/Toast";
import {
  createRecipient,
  getAvailableEmployees
} from "../../services/recipientApiService";
import "../../styles/recipients.css";

function AddRecipient() {
  const navigate = useNavigate();
  const [employees, setEmployees] = useState([]);
  const [loadingEmployees, setLoadingEmployees] = useState(true);
  const [employeeLoadError, setEmployeeLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState(null);

  const loadAvailableEmployees = async () => {
    setLoadingEmployees(true);
    setEmployeeLoadError("");
    try {
      setEmployees(await getAvailableEmployees());
    } catch (error) {
      console.error("Unable to load available employees:", error);
      setEmployeeLoadError(
        error instanceof Error
          ? error.message
          : "Unable to load available employees."
      );
    } finally {
      setLoadingEmployees(false);
    }
  };

  useEffect(() => {
    let isMounted = true;
    getAvailableEmployees()
      .then(availableEmployees => {
        if (isMounted) {
          setEmployees(availableEmployees);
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
      })
      .finally(() => {
        if (isMounted) {
          setLoadingEmployees(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, []);

  const handleSubmit = async values => {
    setSaving(true);

    try {
      const recipient = await createRecipient(values);
      const message = `${recipient.recipientName} was added as a recipient.`;

      navigate("/recipients", {
        state: {
          recipientToast: {
            type: "success",
            message
          }
        }
      });
    } catch (error) {
      console.error("Unable to add recipient:", error);
      setToast({
        type: "error",
        message: error instanceof Error ? error.message : "Unable to save recipient."
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <main className="recipients-page recipient-editor-page">
      <header className="recipients-page-header">
        <div className="recipient-editor-title">
          <span className="recipient-editor-icon"><UserPlus size={23} /></span>
          <div>
            <span className="recipient-eyebrow">Recipients &amp; Channels</span>
            <h1>Add Recipient</h1>
            <p>Choose a company and item, then configure recipient channels.</p>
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
      {loadingEmployees && (
        <div className="recipient-inline-note" role="status">
          Loading available employees...
        </div>
      )}
      {employeeLoadError && (
        <div className="recipient-page-alert" role="alert">
          {employeeLoadError}{" "}
          <button
            type="button"
            onClick={loadAvailableEmployees}
          >
            Retry
          </button>
        </div>
      )}
      <RecipientForm
        employees={employees}
        onCancel={() => navigate("/recipients")}
        onSubmit={handleSubmit}
        saving={saving}
      />
      <Toast onClose={() => setToast(null)} toast={toast} />
    </main>
  );
}

export default AddRecipient;
