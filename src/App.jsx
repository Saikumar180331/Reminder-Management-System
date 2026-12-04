
import { lazy, Suspense } from "react";
import { Navigate, Outlet, Routes, Route } from "react-router-dom";
import { useAuth } from "./context/AuthContext";
import { EmployeeProvider } from "./context/EmployeeProvider";

import Signup from "./pages/Signup";
import Login from "./pages/Login";
import Layout from "./components/Layout";
const Dashboard = lazy(() => import("./pages/Dashboard"));
import Calendar from "./pages/calendar/Calendar";
import Settings from "./pages/settings/Settings";
import ActivityLog from "./pages/activity-log/ActivityLog";
import ReminderLog from "./pages/reminder-log/ReminderLog";

// Employee pages
import Employees from "./pages/employees/Employees";
import AddEmployee from "./pages/employees/AddEmployee";
import EditEmployee from "./pages/employees/EditEmployee";
import EmployeeDetails from "./pages/employees/EmployeeDetails";

import Items from "./pages/items/Items";
import AddItem from "./pages/items/AddItem";
import EditItem from "./pages/items/EditItem";
import ItemDetails from "./pages/items/ItemDetails";
import Recipients from "./pages/recipients/Recipients";
import AddRecipient from "./pages/recipients/AddRecipient";
import EditRecipient from "./pages/recipients/EditRecipient";
import RecipientDetails from "./pages/recipients/RecipientDetails";
import Scheduler from "./pages/scheduler/Scheduler";
import SchedulerDashboard from "./pages/scheduler/SchedulerDashboard";
import SchedulerSettings from "./pages/scheduler/SchedulerSettings";
import ReminderRules from "./pages/scheduler/reminder-rules/ReminderRules";
import AddReminderRule from "./pages/scheduler/reminder-rules/AddReminderRule";
import EditReminderRule from "./pages/scheduler/reminder-rules/EditReminderRule";
import ReminderRuleDetails from "./pages/scheduler/reminder-rules/ReminderRuleDetails";
import FailedJobs from "./pages/scheduler/failed-jobs/FailedJobs";
import FailedJobDetails from "./pages/scheduler/failed-jobs/FailedJobDetails";
import ExecutionHistory from "./pages/scheduler/execution-history/ExecutionHistory";
import ExecutionDetails from "./pages/scheduler/execution-history/ExecutionDetails";
import UpcomingReminders from "./pages/scheduler/upcoming-reminders/UpcomingReminders";
import UpcomingReminderDetails from "./pages/scheduler/upcoming-reminders/UpcomingReminderDetails";

function AuthLoading() {
  return (
    <div role="status" aria-live="polite">
      Checking your session...
    </div>
  );
}

function ProtectedRoute() {
  const { user, authLoading } = useAuth();

  if (authLoading) {
    return <AuthLoading />;
  }
  return user ? <Outlet /> : <Navigate to="/login" replace />;
}

function PublicRoute({ children }) {
  const { user, authLoading } = useAuth();

  if (authLoading) {
    return <AuthLoading />;
  }
  return user ? <Navigate to="/dashboard" replace /> : children;
}

function App() {
  const { user, authLoading } = useAuth();

  return (
    <Routes>
      {/* Authentication Routes */}
      <Route
        path="/signup"
        element={
          <PublicRoute>
            <Signup />
          </PublicRoute>
        }
      />

      <Route
        path="/login"
        element={
          <PublicRoute>
            <Login />
          </PublicRoute>
        }
      />

      {/* Protected Routes */}
      <Route element={<ProtectedRoute />}>
        <Route element={<EmployeeProvider><Layout /></EmployeeProvider>}>

          {/* Dashboard */}
          <Route
            path="/dashboard"
            element={
              <Suspense fallback={<div role="status">Loading dashboard...</div>}>
                <Dashboard />
              </Suspense>
            }
          />

          {/* Employee Routes */}
          <Route path="/employees" element={<Employees />} />
          <Route path="/employees/add" element={<AddEmployee />} />
          <Route path="/employees/edit/:id" element={<EditEmployee />} />
          <Route path="/employees/view/:id" element={<EmployeeDetails />} />

          {/* Items Modules */}
          <Route path="/items" element={<Items />} />
          <Route path="/items/add" element={<AddItem />} />
          <Route path="/items/view/:id" element={<ItemDetails />} />
          <Route path="/items/edit/:id" element={<EditItem />} />
          {/* Other Modules */}
          <Route path="/calendar" element={<Calendar />} />
          <Route path="/activity-log" element={<ActivityLog />} />
          <Route path="/reminder-log" element={<ReminderLog />} />
          <Route path="/recipients" element={<Recipients />} />
          <Route path="/recipients/add" element={<AddRecipient />} />
          <Route path="/recipients/view/:id" element={<RecipientDetails />} />
          <Route path="/recipients/edit/:id" element={<EditRecipient />} />
          <Route path="/scheduler" element={<Scheduler />}>
            <Route index element={<SchedulerDashboard />} />
            <Route path="settings" element={<SchedulerSettings />} />
            <Route path="reminder-rules" element={<ReminderRules />} />
            <Route path="reminder-rules/add" element={<AddReminderRule />} />
            <Route path="reminder-rules/edit/:id" element={<EditReminderRule />} />
            <Route path="reminder-rules/view/:id" element={<ReminderRuleDetails />} />
            <Route path="failed-jobs" element={<FailedJobs />} />
            <Route path="failed-jobs/:id" element={<FailedJobDetails />} />
            <Route path="execution-history" element={<ExecutionHistory />} />
            <Route path="execution-history/:id" element={<ExecutionDetails />} />
            <Route path="upcoming-reminders" element={<UpcomingReminders />} />
            <Route path="upcoming-reminders/:itemId/:ruleId" element={<UpcomingReminderDetails />} />
          </Route>
          <Route path="/settings" element={<Settings />} />

        </Route>
      </Route>

      {/* Default Routes */}
      <Route
        path="/"
        element={
          authLoading
            ? <AuthLoading />
            : <Navigate to={user ? "/dashboard" : "/login"} replace />
        }
      />

      <Route
        path="*"
        element={
          authLoading
            ? <AuthLoading />
            : <Navigate to={user ? "/dashboard" : "/login"} replace />
        }
      />
    </Routes>
  );
}

export default App;
