
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "../../services/apiClient";
import { getCalendarSettings } from "../../services/calendarService";

import {
  Plus,
  Search,
  Eye,
  Pencil,
  Trash2,
  Package,
  CheckCircle,
  Clock,
  AlertTriangle,
  Filter,
  CalendarDays,
  RefreshCw,
  Upload
} from "lucide-react";

import DeleteItem from "./DeleteItem";
import MarkAsRenewedModal from "./MarkAsRenewedModal";
import { getItemStatus } from "../../utils/calendarUtils";
import {
  formatDisplayDateTime,
  normalizeDateTimeInput
} from "../../utils/dateUtils";
import "../../styles/items.css";

const ITEM_API = "/api/items";
const EMPLOYEE_API = "/api/employees";
const COMPANY_API = "/api/companies/active";

const VALID_CATEGORIES = [
  "Certifications",
  "Contracts",
  "Licenses",
  "Documents",
  "Appointments",
  "Internal Deadlines",
  "Other"
];

function getStatus(expiryDate, timeZone) {
  const status = getItemStatus(expiryDate, timeZone);
  return status === "Expiring Today" ? "Expiring Soon" : status;
}

function formatDateTime(value, sourceTimeZone) {
  return formatDisplayDateTime(value, "-", sourceTimeZone);
}

// Parse CSV while supporting quoted values and commas
function parseCSV(text) {
  const rows = [];

  let row = [];
  let value = "";
  let quoted = false;

  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    const next = text[i + 1];

    if (char === '"' && quoted && next === '"') {
      value += '"';
      i++;
    } else if (char === '"') {
      quoted = !quoted;
    } else if (char === "," && !quoted) {
      row.push(value.trim());
      value = "";
    } else if (
      (char === "\n" || char === "\r") &&
      !quoted
    ) {
      if (char === "\r" && next === "\n") {
        i++;
      }

      row.push(value.trim());

      if (row.some(cell => cell !== "")) {
        rows.push(row);
      }

      row = [];
      value = "";
    } else {
      value += char;
    }
  }

  if (quoted) {
    throw new Error("CSV contains an unclosed quotation mark.");
  }

  row.push(value.trim());

  if (row.some(cell => cell !== "")) {
    rows.push(row);
  }

  return rows;
}

function Items() {
  const navigate = useNavigate();

  const [items, setItems] = useState([]);
  const [employees, setEmployees] = useState([]);
  const [companies, setCompanies] = useState([]);
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [employeeFilter, setEmployeeFilter] = useState("");
  const [expiryFrom, setExpiryFrom] = useState("");
  const [expiryTo, setExpiryTo] = useState("");
  const [deleteItem, setDeleteItem] = useState(null);
  const [renewalItem, setRenewalItem] = useState(null);
  const [renewalMessage, setRenewalMessage] = useState("");

  const [importMessage, setImportMessage] = useState("");
  const [importError, setImportError] = useState("");
  const [isImporting, setIsImporting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [employeeError, setEmployeeError] = useState("");
  const [loadingEmployees, setLoadingEmployees] = useState(true);
  const [companyError, setCompanyError] = useState("");
  const [loadingCompanies, setLoadingCompanies] = useState(true);
  const [appTimezone, setAppTimezone] = useState("");
  const [timezoneError, setTimezoneError] = useState("");

  const loadItems = useCallback(async () => {
    try {
      setLoading(true);
      const response = await apiFetch(ITEM_API);
      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.message || "Unable to load items.");
      }
      if (!Array.isArray(data)) {
        throw new Error("The item server returned an invalid list.");
      }

      setError("");
      setItems(data);
    } catch (loadError) {
      console.error("Unable to load items:", loadError);
      setError(loadError instanceof Error
        ? loadError.message
        : "Unable to load items.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;

    const fetchItems = async () => {
      try {
        const response = await apiFetch(ITEM_API);
        const data = await response.json();

        if (!response.ok) {
          throw new Error(data.message || "Unable to load items.");
        }
        if (!Array.isArray(data)) {
          throw new Error("The item server returned an invalid list.");
        }

        if (active) {
          setItems(data);
          setError("");
        }
      } catch (loadError) {
        console.error("Unable to load items:", loadError);
        if (active) {
          setError(loadError instanceof Error
            ? loadError.message
            : "Unable to load items.");
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    const fetchEmployees = async () => {
      try {
        const response = await apiFetch(EMPLOYEE_API);
        const data = await response.json();

        if (!response.ok) {
          throw new Error(data.message || "Unable to load employees.");
        }
        if (!Array.isArray(data)) {
          throw new Error("The employee server returned an invalid list.");
        }

        if (active) {
          setEmployees(data);
          setEmployeeError("");
        }
      } catch (loadError) {
        console.error("Unable to load employees for CSV import:", loadError);
        if (active) {
          setEmployeeError(loadError instanceof Error
            ? loadError.message
            : "Unable to load employees.");
        }
      } finally {
        if (active) {
          setLoadingEmployees(false);
        }
      }
    };

    const fetchCompanies = async () => {
      try {
        const response = await apiFetch(COMPANY_API);
        const data = await response.json();

        if (!response.ok) {
          throw new Error(data.message || "Unable to load companies.");
        }
        if (!Array.isArray(data)) {
          throw new Error("The company server returned an invalid list.");
        }

        if (active) {
          setCompanies(data);
          setCompanyError("");
        }
      } catch (loadError) {
        console.error("Unable to load companies for CSV import:", loadError);
        if (active) {
          setCompanyError(loadError instanceof Error
            ? loadError.message
            : "Unable to load companies.");
        }
      } finally {
        if (active) {
          setLoadingCompanies(false);
        }
      }
    };

    const fetchSettings = async () => {
      try {
        const settings = await getCalendarSettings();
        if (active) {
          setAppTimezone(settings.timezone);
          setTimezoneError("");
        }
      } catch (settingsLoadError) {
        if (active) {
          setTimezoneError(settingsLoadError.message || "Unable to load application timezone.");
        }
      }
    };

    fetchItems();
    fetchEmployees();
    fetchCompanies();
    fetchSettings();
    return () => {
      active = false;
    };
  }, []);

  // Calculate statuses dynamically
  const updatedItems = useMemo(() => {
    return items.map(item => ({
      ...item,
      status: getStatus(item.expiry_date, appTimezone)
    }));
  }, [items, appTimezone]);

  // Search and filter
  const filteredItems = updatedItems.filter(item => {
    const searchValue = search.trim().toLowerCase();
    const searchMatch = !searchValue || [
      item.item_id,
      item.item_name,
      item.category,
      item.company_name,
      item.employee_name,
      item.employee_email
    ].some(value => String(value || "").toLowerCase().includes(searchValue));

    const categoryMatch =
      categoryFilter === "All" ||
      item.category === categoryFilter;

    const statusMatch =
      statusFilter === "All" ||
      item.status === statusFilter;
    const employeeValue = employeeFilter.trim().toLowerCase();
    const employeeMatch = !employeeValue || [
      item.employee_name,
      item.employee_email,
      item.employee_id
    ].some(value => String(value || "").toLowerCase().includes(employeeValue));
    const expiryDateKey = String(item.expiry_date || "").slice(0, 10);
    const expiryFromMatch = !expiryFrom || expiryDateKey >= expiryFrom;
    const expiryToMatch = !expiryTo || expiryDateKey <= expiryTo;

    return (
      searchMatch &&
      categoryMatch &&
      statusMatch &&
      employeeMatch &&
      expiryFromMatch &&
      expiryToMatch
    );
  });

  // Statistics
  const totalItems = items.length;

  const activeItems = updatedItems.filter(
    item => item.status === "Active"
  ).length;

  const upcomingItems = updatedItems.filter(
    item => item.status === "Upcoming"
  ).length;

  const expiringItems = updatedItems.filter(
    item => item.status === "Expiring Soon"
  ).length;

  const expiredItems = updatedItems.filter(
    item => item.status === "Expired"
  ).length;

  const handleDelete = async () => {
    if (!deleteItem) return;

    setError("");
    try {
      const response = await apiFetch(`${ITEM_API}/${deleteItem.id}`, {
        method: "DELETE"
      });
      const result = await response.json();
      if (!response.ok) {
        throw new Error(result.message || "Unable to delete item.");
      }

      setItems(currentItems => currentItems.filter(
        item => item.id !== deleteItem.id
      ));
    } catch (deleteError) {
      console.error("Unable to delete item:", deleteError);
      setError(deleteError instanceof Error
        ? deleteError.message
        : "Unable to delete item.");
      return;
    }

    setDeleteItem(null);
  };

  // CSV Import
  const handleCSVImport = event => {
    const file = event.target.files?.[0];

    if (!file) return;

    setImportMessage("");
    setImportError("");

    if (!file.name.toLowerCase().endsWith(".csv")) {
      setImportError("Please select a valid CSV file.");
      event.target.value = "";
      return;
    }
    if (companyError || companies.length === 0) {
      setImportError(
        companyError || "No active companies are available for item import."
      );
      event.target.value = "";
      return;
    }

    setIsImporting(true);

    const reader = new FileReader();

    reader.onload = async e => {
      try {
        const csvText = e.target.result;

        const rows = parseCSV(csvText);

        if (rows.length < 2) {
          throw new Error(
            "CSV file contains no item records."
          );
        }

        // Read column names
        const headers = rows[0].map(header =>
          header.replace(/^\uFEFF/, "").trim().toLowerCase()
        );

        const requiredHeaders = [
          "item id",
          "item name",
          "category",
          "company",
          "issue date",
          "expiry date"
        ];

        const missingHeaders = requiredHeaders.filter(
          header => !headers.includes(header)
        );

        if (missingHeaders.length > 0) {
          throw new Error(
            `Missing columns: ${missingHeaders.join(", ")}`
          );
        }

        const column = name => headers.indexOf(name);
        const existingIds = new Set(
          items.map(item =>
            String(item.item_id || "").trim().toLowerCase()
          )
        );
        const fileIds = new Set();
        const errors = [];
        const validRows = [];

        rows.slice(1).forEach((row, index) => {
          const line = index + 2;

          if (row.length !== headers.length) {
            errors.push(
              `Row ${line}: Incorrect number of columns.`
            );
            return;
          }

          const itemId = row[column("item id")]?.trim();
          const itemName = row[column("item name")]?.trim();
          const category = row[column("category")]?.trim();
          const companyName = row[column("company")]?.trim();
          const employeeColumn = column("assigned employee");
          const employeeName = employeeColumn >= 0
            ? row[employeeColumn]?.trim()
            : "";

          const issueDate = normalizeDateTimeInput(
            row[column("issue date")]
          );

          const expiryDate = normalizeDateTimeInput(
            row[column("expiry date")]
          );

          // Required fields
          if (
            !itemId ||
            !itemName ||
            !category ||
            !companyName
          ) {
            errors.push(
              `Row ${line}: Required fields are missing.`
            );
            return;
          }

          // Duplicate Item ID validation
          const idKey = itemId.toLowerCase();

          if (
            existingIds.has(idKey) ||
            fileIds.has(idKey)
          ) {
            errors.push(
              `Row ${line}: Duplicate Item ID ${itemId}.`
            );
            return;
          }

          // Date validation
          if (!issueDate || !expiryDate) {
            errors.push(
              `Row ${line}: Invalid issue date or expiry date.`
            );
            return;
          }

          if (expiryDate < issueDate) {
            errors.push(
              `Row ${line}: Expiry date cannot be before issue date.`
            );
            return;
          }

          // Category validation
          const matchedCategory = VALID_CATEGORIES.find(
            categoryName =>
              categoryName.toLowerCase() === category.toLowerCase()
          );

          if (!matchedCategory) {
            errors.push(
              `Row ${line}: Invalid category ${category}.`
            );
            return;
          }

          const companyValue = companyName.toLowerCase();
          const companyMatches = companies.filter(company =>
            String(company.company_name || "").trim().toLowerCase() === companyValue ||
            String(company.id) === companyName
          );
          if (companyMatches.length !== 1) {
            errors.push(
              `Row ${line}: ${companyMatches.length === 0
                ? `No company matches "${companyName}".`
                : `"${companyName}" matches multiple companies.`}`
            );
            return;
          }

          let employeeId = null;
          if (employeeName) {
            if (employeeError) {
              errors.push(
                `Row ${line}: Employee data could not be loaded: ${employeeError}`
              );
              return;
            }
            const employeeValue = employeeName.toLowerCase();
            const employeeMatches = employees.filter(employee =>
              String(employee.name || "").trim().toLowerCase() === employeeValue ||
              String(employee.email || "").trim().toLowerCase() === employeeValue ||
              String(employee.id) === employeeName
            );
            if (employeeMatches.length === 0) {
              errors.push(
                `Row ${line}: No employee matches "${employeeName}".`
              );
              return;
            }
            if (employeeMatches.length > 1) {
              errors.push(
                `Row ${line}: "${employeeName}" matches multiple employees; use a unique name, email, or employee ID.`
              );
              return;
            }
            employeeId = employeeMatches[0].id;
          }

          fileIds.add(idKey);

          validRows.push({
            line,
            item_id: itemId,
            item_name: itemName,
            category: matchedCategory,
            company_id: companyMatches[0].id,
            employee_id: employeeId,
            issue_date: issueDate,
            expiry_date: expiryDate
          });
        });

        let importedCount = 0;
        for (const row of validRows) {
          try {
            const response = await apiFetch(ITEM_API, {
              method: "POST",
              headers: {
                "Content-Type": "application/json"
              },
              body: JSON.stringify({
                item_id: row.item_id,
                item_name: row.item_name,
                category: row.category,
                company_id: row.company_id,
                employee_id: row.employee_id,
                issue_date: row.issue_date,
                expiry_date: row.expiry_date
              })
            });
            const result = await response.json();
            if (!response.ok) {
              throw new Error(result.message || "Unable to import item.");
            }
            importedCount += 1;
          } catch (importError) {
            errors.push(`Row ${row.line}: ${
              importError instanceof Error
                ? importError.message
                : "Unable to import item."
            }`);
          }
        }

        if (importedCount > 0) {
          await loadItems();
        }

        // Display import results
        if (errors.length > 0) {
          setImportError(
            `${importedCount} items imported successfully.\n` +
            `${errors.length} rows skipped.\n\n` +
            errors.slice(0, 10).join("\n")
          );
        } else {
          setImportMessage(
            `${importedCount} items imported successfully!`
          );
        }

      } catch (error) {
        setImportError(
          error instanceof Error ? error.message : "Unable to import CSV file."
        );
      } finally {
        setIsImporting(false);
      }
    };

    reader.onerror = () => {
      setImportError("Unable to read the selected CSV file.");
      setIsImporting(false);
    };

    reader.readAsText(file);

    // Allow selecting the same file again
    event.target.value = "";
  };

  return (
    <div className="items-page">

      {/* Header */}
      <div className="items-header">

        <div>
          <h1>Items Management</h1>
          <p>
            Manage your items and monitor their expiry dates.
          </p>
        </div>

        <div className="items-header-actions">

          {/* Hidden CSV input */}
          <input
            type="file"
            id="csvImport"
            accept=".csv,text/csv"
            hidden
            onChange={handleCSVImport}
          />

          {/* Import CSV */}
          <button
            className="items-import-btn"
            onClick={() =>
              document.getElementById("csvImport").click()
            }
            disabled={isImporting || loading || loadingCompanies}
          >
            <Upload size={18} />
            {isImporting ? "Importing..." : "Import CSV"}
          </button>

          {/* Add New Item */}
          <button
            className="items-add-btn"
            onClick={() => navigate("/items/add")}
          >
            <Plus size={18} />
            Add New Item
          </button>

        </div>
      </div>

      {/* Import Messages */}
      {importMessage && (
        <div className="csv-success-message">
          <CheckCircle size={18} />
          {importMessage}
        </div>
      )}

      {importError && (
        <div className="csv-error-message">
          <AlertTriangle size={18} />
          <pre>{importError}</pre>
        </div>
      )}
      {renewalMessage && (
        <div className="csv-success-message" role="status">
          <CheckCircle size={18} />
          {renewalMessage}
        </div>
      )}
      {error && (
        <div className="csv-error-message" role="alert">
          <AlertTriangle size={18} />
          <pre>{error}</pre>
        </div>
      )}
      {timezoneError && (
        <div className="csv-error-message" role="alert">
          <AlertTriangle size={18} />
          <pre>{timezoneError}</pre>
        </div>
      )}

      {/* Summary Cards */}
      <div className="items-stats-grid">

        <div className="item-stat-card total-card">
          <div className="item-stat-icon">
            <Package />
          </div>
          <div>
            <h3>Total Items</h3>
            <h2>{totalItems}</h2>
          </div>
        </div>

        <div className="item-stat-card active-card">
          <div className="item-stat-icon">
            <CheckCircle />
          </div>
          <div>
            <h3>Active Items</h3>
            <h2>{activeItems}</h2>
          </div>
        </div>

        <div className="item-stat-card upcoming-card">
          <div className="item-stat-icon">
            <Clock />
          </div>
          <div>
            <h3>Upcoming</h3>
            <h2>{upcomingItems}</h2>
          </div>
        </div>

        <div className="item-stat-card expiring-card">
          <div className="item-stat-icon">
            <AlertTriangle />
          </div>
          <div>
            <h3>Expiring Soon</h3>
            <h2>{expiringItems}</h2>
          </div>
        </div>

        <div className="item-stat-card expired-card">
          <div className="item-stat-icon">
            <CalendarDays />
          </div>
          <div>
            <h3>Expired</h3>
            <h2>{expiredItems}</h2>
          </div>
        </div>

      </div>

      {/* Search and Filters */}
      <div className="items-toolbar">

        <div className="items-search">
          <Search size={19} />

          <input
            type="text"
            placeholder="Search item ID, name, category or employee..."
            value={search}
            onChange={e => setSearch(e.target.value)}
          />
        </div>

        <div className="items-filter">
          <input
            aria-label="Filter by employee"
            type="search"
            placeholder="Employee"
            value={employeeFilter}
            onChange={e => setEmployeeFilter(e.target.value)}
          />
        </div>

        <div className="items-filter">
          <label htmlFor="expiryFrom">Expiry from</label>
          <input
            id="expiryFrom"
            type="date"
            value={expiryFrom}
            onChange={e => setExpiryFrom(e.target.value)}
          />
        </div>

        <div className="items-filter">
          <label htmlFor="expiryTo">Expiry to</label>
          <input
            id="expiryTo"
            type="date"
            value={expiryTo}
            onChange={e => setExpiryTo(e.target.value)}
          />
        </div>

        <div className="items-filter">
          <Filter size={17} />

          <select
            value={categoryFilter}
            onChange={e => setCategoryFilter(e.target.value)}
          >
            <option value="All">All Categories</option>
            {VALID_CATEGORIES.map(category => (
              <option key={category} value={category}>
                {category}
              </option>
            ))}
          </select>
        </div>

        <div className="items-filter">

          <select
            value={statusFilter}
            onChange={e => setStatusFilter(e.target.value)}
          >
            <option value="All">All Status</option>
            <option value="Active">Active</option>
            <option value="Upcoming">Upcoming</option>
            <option value="Expiring Soon">Expiring Soon</option>
            <option value="Expired">Expired</option>
            <option value="Completed">Completed</option>
          </select>

        </div>

        <button
          className="items-reset-btn"
          onClick={() => {
            setSearch("");
            setCategoryFilter("All");
            setStatusFilter("All");
            setEmployeeFilter("");
            setExpiryFrom("");
            setExpiryTo("");
          }}
          title="Reset filters"
        >
          <RefreshCw size={17} />
        </button>

      </div>

      {/* Items Table */}
      <div className="items-table-container">

        <div className="items-table-heading">

          <div>
            <h2>All Items</h2>
            <p>
              View and manage your registered items.
            </p>
          </div>

          <span className="items-count">
            {filteredItems.length} Records
          </span>

        </div>

        <div className="items-table-scroll">

          <table className="items-table">

            <thead>
              <tr>
                <th>Item ID</th>
                <th>Item Name</th>
                <th>Category</th>
                <th>Company</th>
                <th>Assigned Employee</th>
                <th>Issue Date &amp; Time</th>
                <th>Expiry Date &amp; Time</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>

            <tbody>

              {loading ? (
                <tr>
                  <td colSpan="9" className="items-empty">
                    Loading items...
                  </td>
                </tr>
              ) : filteredItems.length > 0 ? (

                filteredItems.map(item => (

                  <tr key={item.id}>

                    <td className="item-id-cell">
                      {item.item_id}
                    </td>

                    <td className="item-name-cell">
                      {item.item_name}
                    </td>

                    <td>{item.category}</td>

                    <td>{item.company_name || "-"}</td>

                    <td>{item.employee_name || "-"}</td>

                    <td>{formatDateTime(item.issue_date, appTimezone)}</td>

                    <td>{formatDateTime(item.expiry_date, appTimezone)}</td>

                    <td>
                      <span
                        className={`item-status ${item.status
                          .toLowerCase()
                          .replace(/\s+/g, "-")}`}
                      >
                        {item.status}
                      </span>
                    </td>

                    <td>
                      <div className="item-action-buttons">

                        {/* View */}
                        <button
                          className="item-view-btn"
                          title="View"
                          onClick={() =>
                            navigate(`/items/view/${item.id}`)
                          }
                        >
                          <Eye size={17} />
                        </button>

                        {/* Edit */}
                        <button
                          className="item-edit-btn"
                          title="Edit"
                          onClick={() =>
                            navigate(`/items/edit/${item.id}`)
                          }
                        >
                          <Pencil size={17} />
                        </button>

                        <button
                          className="item-renew-btn"
                          title="Mark as Renewed"
                          onClick={() => setRenewalItem(item)}
                        >
                          <RefreshCw size={17} />
                        </button>

                        {/* Delete */}
                        <button
                          className="item-delete-btn"
                          title="Delete"
                          onClick={() => setDeleteItem(item)}
                        >
                          <Trash2 size={17} />
                        </button>

                      </div>
                    </td>

                  </tr>

                ))

              ) : (

                <tr>
                  <td colSpan="9" className="items-empty">
                    <Package size={42} />

                    <h3>No Items Found</h3>

                    <p>
                      Add a new item, import a CSV file,
                      or change your search filters.
                    </p>
                  </td>
                </tr>

              )}

            </tbody>

          </table>

        </div>
      </div>

      {/* Delete Confirmation */}
      {deleteItem && (
        <DeleteItem
          item={deleteItem}
          onCancel={() => setDeleteItem(null)}
          onConfirm={handleDelete}
        />
      )}

      {renewalItem && (
        <MarkAsRenewedModal
          item={renewalItem}
          onCancel={() => setRenewalItem(null)}
          onConfirmed={(result) => {
            setItems(currentItems =>
              currentItems.map(currentItem =>
                currentItem.id === renewalItem.id
                  ? {
                      ...currentItem,
                      expiry_date: result.new_expiry_date,
                      renewal_duration_years:
                        currentItem.renewal_duration_years,
                    }
                  : currentItem,
              ),
            );
            setRenewalMessage(
              `${renewalItem.item_name} renewed successfully. New expiry date: ${formatDisplayDateTime(result.new_expiry_date, "-", appTimezone)}.`,
            );
            setRenewalItem(null);
          }}
        />
      )}

    </div>
  );
}

export default Items;
