import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Hash,
  Mail,
  MessageSquare,
  Plus,
  Settings2,
  UsersRound
} from "lucide-react";
import DeleteRecipient from "./components/DeleteRecipient";
import EmailConfigurationModal from "./components/EmailConfigurationModal";
import RecipientDetailsModal from "./components/RecipientDetailsModal";
import RecipientFilters from "./components/RecipientFilters";
import RecipientTable from "./components/RecipientTable";
import Toast from "./components/Toast";
import {
  deleteRecipient,
  getRecipients
} from "../../services/recipientApiService";
import { getRecipientStatus } from "../../services/recipientService";
import "../../styles/recipients.css";

const PAGE_SIZE = 10;

function Recipients() {
  const navigate = useNavigate();
  const location = useLocation();
  const [recipients, setRecipients] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [search, setSearch] = useState("");
  const [channelFilter, setChannelFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [sort, setSort] = useState("created-desc");
  const [page, setPage] = useState(1);
  const [selectedRecipient, setSelectedRecipient] = useState(null);
  const [recipientToDelete, setRecipientToDelete] = useState(null);
  const [emailConfigurationOpen, setEmailConfigurationOpen] = useState(false);
  const [toast, setToast] = useState(null);
  const handledToast = useRef(false);

  const reloadRecipients = async () => {
    setLoading(true);
    setLoadError("");

    try {
      setRecipients(await getRecipients());
    } catch (error) {
      console.error("Unable to load recipients:", error);
      setLoadError(
        error instanceof Error ? error.message : "Unable to load recipients."
      );
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let isMounted = true;
    getRecipients()
      .then(loadedRecipients => {
        if (isMounted) {
          setRecipients(loadedRecipients);
          setLoadError("");
        }
      })
      .catch(error => {
        console.error("Unable to load recipients:", error);
        if (isMounted) {
          setLoadError(
            error instanceof Error ? error.message : "Unable to load recipients."
          );
        }
      })
      .finally(() => {
        if (isMounted) {
          setLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, []);

  useEffect(() => {
    const pendingToast = location.state?.recipientToast;

    if (pendingToast && !handledToast.current) {
      handledToast.current = true;
      setToast(pendingToast);
      navigate(location.pathname, { replace: true, state: null });
    }
  }, [location.pathname, location.state, navigate]);

  useEffect(() => {
    if (!selectedRecipient && !recipientToDelete) {
      return undefined;
    }

    const closeOnEscape = event => {
      if (event.key === "Escape") {
        setSelectedRecipient(null);
        setRecipientToDelete(null);
      }
    };

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [selectedRecipient, recipientToDelete]);

  const recipientsWithStatus = useMemo(
    () => recipients.map(recipient => ({
      ...recipient,
      status: getRecipientStatus(recipient)
    })),
    [recipients]
  );

  const summary = useMemo(() => ({
    total: recipientsWithStatus.length,
    email: recipientsWithStatus.filter(recipient => recipient.channels?.email).length,
    sms: recipientsWithStatus.filter(recipient => recipient.channels?.sms).length,
    slack: recipientsWithStatus.filter(recipient => recipient.channels?.slack).length,
    active: recipientsWithStatus.filter(recipient => recipient.status === "Active").length
  }), [recipientsWithStatus]);

  const filteredRecipients = useMemo(() => {
    const query = search.trim().toLowerCase();
    const matches = recipientsWithStatus.filter(recipient => {
      const searchableFields = [
        recipient.companyName,
        recipient.itemName,
        recipient.recipientName,
        recipient.employeeName,
        recipient.employeeId,
        recipient.email,
        recipient.mobileNumber
      ];
      const matchesSearch = !query || searchableFields.some(value =>
        String(value || "").toLowerCase().includes(query)
      );
      const matchesChannel =
        channelFilter === "All" || recipient.channels?.[channelFilter] === true;
      const matchesStatus =
        statusFilter === "All" || recipient.status === statusFilter;

      return matchesSearch && matchesChannel && matchesStatus;
    });

    return matches.sort((first, second) => {
      if (sort === "name-asc") {
        return first.recipientName.localeCompare(second.recipientName);
      }
      if (sort === "name-desc") {
        return second.recipientName.localeCompare(first.recipientName);
      }

      const dateOrder =
        new Date(first.createdAt).getTime() - new Date(second.createdAt).getTime();
      return sort === "created-asc" ? dateOrder : -dateOrder;
    });
  }, [recipientsWithStatus, search, channelFilter, statusFilter, sort]);

  const visibleRecipients = filteredRecipients.slice(
    (page - 1) * PAGE_SIZE,
    page * PAGE_SIZE
  );

  const deleteSelectedRecipient = async () => {
    try {
      await deleteRecipient(recipientToDelete.id);

      const message = `${recipientToDelete.recipientName} was deleted.`;

      await reloadRecipients();
      setRecipientToDelete(null);
      setPage(1);
      setToast({
        type: "success",
        message
      });
    } catch (error) {
      console.error("Unable to delete recipient:", error);
      setToast({
        type: "error",
        message: error instanceof Error ? error.message : "Unable to delete recipient."
      });
    }
  };

  const updateFilter = setter => value => {
    setter(value);
    setPage(1);
  };

  return (
    <main className="recipients-page">
      <header className="recipients-page-header">
        <div>
          <span className="recipient-eyebrow">Notifications</span>
          <h1>Recipients &amp; Channels</h1>
          <p>Manage who receives reminders and how they are configured to receive them.</p>
        </div>
        <div className="recipient-header-actions">
          <button
            className="recipient-button recipient-button-secondary"
            type="button"
            onClick={() => setEmailConfigurationOpen(true)}
          >
            <Settings2 size={17} />
            Email Configuration
          </button>
          <button
            className="recipient-button recipient-button-primary"
            type="button"
            onClick={() => navigate("/recipients/add")}
          >
            <Plus size={18} />
            Add Recipient
          </button>
        </div>
      </header>

      {loadError && (
        <div className="recipient-page-alert" role="alert">
          Recipients could not be loaded: {loadError}
        </div>
      )}

      {loading && (
        <div className="recipient-inline-note recipient-page-note" role="status">
          Loading recipients...
        </div>
      )}

      <section className="recipient-summary-grid" aria-label="Recipient summary">
        <SummaryCard icon={UsersRound} label="Total Recipients" value={summary.total} tone="blue" />
        <SummaryCard icon={Mail} label="Email Enabled" value={summary.email} tone="violet" />
        <SummaryCard icon={MessageSquare} label="SMS Enabled" value={summary.sms} tone="green" />
        <SummaryCard icon={Hash} label="Slack Enabled" value={summary.slack} tone="orange" />
        <SummaryCard icon={Activity} label="Active Recipients" value={summary.active} tone="teal" />
      </section>

      <RecipientFilters
        channel={channelFilter}
        onChannelChange={updateFilter(setChannelFilter)}
        onSearchChange={updateFilter(setSearch)}
        onSortChange={updateFilter(setSort)}
        onStatusChange={updateFilter(setStatusFilter)}
        search={search}
        sort={sort}
        status={statusFilter}
      />

      {loadError && (
        <button
          className="recipient-button recipient-button-secondary"
          type="button"
          onClick={reloadRecipients}
        >
          Retry
        </button>
      )}

      <RecipientTable
        onDelete={setRecipientToDelete}
        onEdit={recipient => navigate(`/recipients/edit/${recipient.id}`)}
        onPageChange={setPage}
        onView={setSelectedRecipient}
        page={page}
        pageSize={PAGE_SIZE}
        recipients={visibleRecipients}
        total={filteredRecipients.length}
      />

      <RecipientDetailsModal
        employee={selectedRecipient ? {
          id: selectedRecipient.employeeId,
          name: selectedRecipient.employeeName,
          email: selectedRecipient.email,
          phone: selectedRecipient.mobileNumber
        } : null}
        onClose={() => setSelectedRecipient(null)}
        onEdit={() => {
          const recipient = selectedRecipient;
          setSelectedRecipient(null);
          navigate(`/recipients/edit/${recipient.id}`);
        }}
        onOpenDetails={() => {
          const recipient = selectedRecipient;
          setSelectedRecipient(null);
          navigate(`/recipients/view/${recipient.id}`);
        }}

        recipient={selectedRecipient}
      />

      <DeleteRecipient
        onCancel={() => setRecipientToDelete(null)}
        onConfirm={deleteSelectedRecipient}
        recipient={recipientToDelete}
      />

      <Toast onClose={() => setToast(null)} toast={toast} />
      {emailConfigurationOpen && (
        <EmailConfigurationModal onClose={() => setEmailConfigurationOpen(false)} />
      )}
    </main>
  );
}

function SummaryCard({ icon: Icon, label, value, tone }) {
  return (
    <article className={`recipient-summary-card recipient-summary-${tone}`}>
      <span className="recipient-summary-icon"><Icon size={20} /></span>
      <div>
        <span>{label}</span>
        <strong>{value.toLocaleString("en-US")}</strong>
      </div>
    </article>
  );
}

export default Recipients;
