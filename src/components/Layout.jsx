
import { useEffect, useState } from "react";
import { Outlet, NavLink, useNavigate } from "react-router-dom";

import {
  LayoutDashboard,
  Users,
  Package,
  CalendarDays,
  Activity,
  Bell,
  UserPlus,
  Clock,
  Settings,
  LogOut
} from "lucide-react";

import { useAuth } from "../context/AuthContext";
import {
  getOrganizationName,
  SETTINGS_STORAGE_KEY,
  SETTINGS_UPDATED_EVENT
} from "../utils/settingsUtils";
import "../styles/layout.css";

function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [organizationName, setOrganizationName] = useState(getOrganizationName);
  const [logoutError, setLogoutError] = useState("");
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  useEffect(() => {
    const handleSettingsUpdate = event => {
      const updatedName = event.detail?.general?.organizationName;
      setOrganizationName(
        typeof updatedName === "string" && updatedName.trim()
          ? updatedName.trim()
          : getOrganizationName()
      );
    };

    const handleStorageUpdate = event => {
      if (event.key === SETTINGS_STORAGE_KEY) {
        setOrganizationName(getOrganizationName());
      }
    };

    window.addEventListener(SETTINGS_UPDATED_EVENT, handleSettingsUpdate);
    window.addEventListener("storage", handleStorageUpdate);

    return () => {
      window.removeEventListener(SETTINGS_UPDATED_EVENT, handleSettingsUpdate);
      window.removeEventListener("storage", handleStorageUpdate);
    };
  }, []);

  useEffect(() => {
    document.title = organizationName;
  }, [organizationName]);

  // Sidebar navigation items
  const menuItems = [
    {
      name: "Dashboard",
      path: "/dashboard",
      icon: LayoutDashboard
    },
    {
      name: "Employees",
      path: "/employees",
      icon: Users
    },
    {
      name: "Items",
      path: "/items",
      icon: Package
    },
    {
      name: "Calendar",
      path: "/calendar",
      icon: CalendarDays
    },
    {
      name: "Activity Log",
      path: "/activity-log",
      icon: Activity
    },
    {
      name: "Reminder Log",
      path: "/reminder-log",
      icon: Bell
    },
    {
      name: "Recipients",
      path: "/recipients",
      icon: UserPlus
    },
    {
      name: "Scheduler",
      path: "/scheduler",
      icon: Clock
    },
    {
      name: "Settings",
      path: "/settings",
      icon: Settings
    }
  ];

  // Logout functionality
  const handleLogout = async () => {
    setLogoutError("");
    setIsLoggingOut(true);

    try {
      await logout();
      navigate("/login", { replace: true });
    } catch (error) {
      setLogoutError(error.message || "Unable to log out. Please try again.");
    } finally {
      setIsLoggingOut(false);
    }
  };

  return (
    <div className="admin-layout">

      {/* HEADER */}
      <header className="top-header">

        <div className="header-title">
          <h1>Reminder Management System</h1>
          <p>Smart Employee & Reminder Administration</p>
        </div>

        <div className="header-right">

          <div className="admin-info">
            <span className="admin-label">Admin Panel</span>

            <span className="admin-email">
              {user?.email || "Admin"}
            </span>
          </div>

          <button
            className="logout-btn"
            onClick={handleLogout}
            disabled={isLoggingOut}
          >
            <LogOut size={17} />
            {isLoggingOut ? "Logging out..." : "Logout"}
          </button>

        </div>
        {logoutError && (
          <p className="logout-error" role="alert">
            {logoutError}
          </p>
        )}

      </header>

      {/* SIDEBAR AND MAIN CONTENT */}
      <div className="main-layout">

        {/* SIDEBAR */}
        <aside className="sidebar">

          <div className="sidebar-heading">
            MAIN MENU
          </div>

          <nav className="sidebar-nav">

            {menuItems.map((item) => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end
                  className={({ isActive }) =>
                    isActive
                      ? "nav-item active"
                      : "nav-item"
                  }
                >
                  <Icon size={19} />
                  <span>{item.name}</span>
                </NavLink>
              );
            })}

          </nav>

          {/* SIDEBAR FOOTER */}
          <div className="sidebar-footer">
            <p>{organizationName}</p>
            <small>Admin Dashboard v1.0</small>
          </div>

        </aside>

        {/* PAGE CONTENT */}
        <main className="content-area">
          <Outlet />
        </main>

      </div>

    </div>
  );
}

export default Layout;
