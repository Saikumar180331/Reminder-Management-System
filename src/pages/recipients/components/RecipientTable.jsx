import {
  ChevronLeft,
  ChevronRight,
  Eye,
  Mail,
  MessageSquare,
  Hash,
  Pencil,
  Trash2,
  UsersRound
} from "lucide-react";

const CHANNELS = [
  { id: "email", label: "Email", icon: Mail },
  { id: "sms", label: "SMS", icon: MessageSquare },
  { id: "slack", label: "Slack", icon: Hash }
];

function RecipientTable({
  recipients,
  page,
  pageSize,
  total,
  onPageChange,
  onView,
  onEdit,
  onDelete
}) {
  const pageCount = Math.max(1, Math.ceil(total / pageSize));

  return (
    <section className="recipient-table-card">
      <div className="recipient-table-heading">
        <div>
          <h2>All Recipients</h2>
          <p>Manage recipient details and notification channel preferences.</p>
        </div>
        <span className="recipient-record-count">{total} records</span>
      </div>

      <div className="recipient-table-scroll">
        <table className="recipient-table">
          <thead>
            <tr>
              <th scope="col">Recipient</th>
              <th scope="col">Item</th>
              <th scope="col">Channel</th>
              <th scope="col">Status</th>
              <th scope="col">Actions</th>
            </tr>
          </thead>
          <tbody>
            {recipients.length > 0 ? recipients.map(recipient => (
              <tr key={recipient.id}>
                <td>
                  <div className="recipient-name-cell">
                    <strong>{recipient.companyName || "Unassigned"}</strong>
                  </div>
                </td>
                <td>{recipient.itemName || "Unassigned"}</td>
                <td>
                  <div className="recipient-table-channels">
                    {CHANNELS.filter(channel => recipient.channels?.[channel.id]).map(channel => {
                      const Icon = channel.icon;

                      return (
                        <span className="recipient-channel-chip" key={channel.id} title={channel.label}>
                          <Icon size={14} />
                          {channel.label}
                        </span>
                      );
                    })}
                    {!CHANNELS.some(channel => recipient.channels?.[channel.id]) && (
                      <span className="recipient-muted">None enabled</span>
                    )}
                  </div>
                </td>
                <td>
                  <span className={`recipient-badge ${recipient.status === "Active" ? "recipient-badge-active" : "recipient-badge-inactive"}`}>
                    {recipient.status}
                  </span>
                </td>
                <td>
                  <div className="recipient-row-actions">
                    <button
                      aria-label={`View ${recipient.recipientName}`}
                      className="recipient-icon-button recipient-view-action"
                      title="View"
                      type="button"
                      onClick={() => onView(recipient)}
                    >
                      <Eye size={16} />
                    </button>
                    <button
                      aria-label={`Edit ${recipient.recipientName}`}
                      className="recipient-icon-button recipient-edit-action"
                      title="Edit"
                      type="button"
                      onClick={() => onEdit(recipient)}
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      aria-label={`Delete ${recipient.recipientName}`}
                      className="recipient-icon-button recipient-delete-action"
                      title="Delete"
                      type="button"
                      onClick={() => onDelete(recipient)}
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </td>
              </tr>
            )) : (
              <tr>
                <td className="recipient-empty-cell" colSpan="5">
                  <div className="recipient-empty-state">
                    <span><UsersRound size={28} /></span>
                    <strong>No recipients found</strong>
                    <p>Add a recipient or adjust the search and filters.</p>
                  </div>
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <footer className="recipient-pagination">
        <span>
          {total === 0
            ? "Showing 0 recipients"
            : `Showing ${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, total)} of ${total}`}
        </span>
        <div className="recipient-pagination-controls">
          <button
            disabled={page <= 1}
            type="button"
            onClick={() => onPageChange(Math.max(1, page - 1))}
          >
            <ChevronLeft size={16} />
            Previous
          </button>
          <span>Page {page} of {pageCount}</span>
          <button
            disabled={page >= pageCount}
            type="button"
            onClick={() => onPageChange(Math.min(pageCount, page + 1))}
          >
            Next
            <ChevronRight size={16} />
          </button>
        </div>
      </footer>
    </section>
  );
}

export default RecipientTable;
