// src/App.jsx
import { BrowserRouter as Router, Navigate, Routes, Route, useLocation } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import { AuthProvider, useAuth } from './context/AuthContext.jsx';
import { ThemeProvider, useTheme } from './context/ThemeContext.jsx';
import Navbar from './components/Navbar.jsx';
import HomePage from './pages/HomePage.jsx';
import AuthPage from './pages/AuthPage.jsx';
import LeaderboardsPage from './pages/LeaderboardsPage.jsx';
import ProfilePage from './pages/ProfilePage.jsx';
import ManagerPage from './pages/ManagerPage.jsx';
import AdminPage from './pages/AdminPage.jsx';
import StatisticsPage from './pages/StatisticsPage.jsx';
import EmployeeStatisticsPage from './pages/EmployeeStatisticsPage.jsx';
import TaskDetailsPage from './pages/TaskDetailsPage.jsx';
import HrWorkspacePage from './pages/HrWorkspacePage.jsx';
import HrRoleComparisonPage from './pages/HrRoleComparisonPage.jsx';
import HrRoleCandidateDetailPage from './pages/HrRoleCandidateDetailPage.jsx';
import HrEmployeeProfilePage from './pages/HrEmployeeProfilePage.jsx';
import HrRoadmapDetailPage from './pages/HrRoadmapDetailPage.jsx';
import EmployeeRoadmapPage from './pages/EmployeeRoadmapPage.jsx';
import VoiceAgentPage from './pages/VoiceAgentPage.jsx';
import McpApp from './mcp/App.tsx';
import { ChatSessionProvider } from './mcp/context/ChatSessionContext.tsx';
import {
  getDefaultRouteForRole,
  hasCompetitionsManagementAccess,
  hasHrWorkspaceAccess,
  hasMcpAccess,
  hasOrgAnalyticsAccess,
} from './utils/roles.js';

function AppToaster() {
  const { theme } = useTheme();
  const isDark = theme === 'dark';
  return (
    <Toaster
      position="top-right"
      containerStyle={{ top: '24px' }}
      toastOptions={{
        duration: 4000,
        style: isDark
          ? { background: '#1e293b', color: '#f8fafc', border: '1px solid #334155' }
          : { background: '#ffffff', color: '#1e293b', border: '1px solid #e2e8f0' },
      }}
    />
  );
}

function SessionRoutes() {
  const { token, isAuthenticated } = useAuth();
  return <ChatSessionProvider key={isAuthenticated ? token : 'signed-out'}><AppRoutes /></ChatSessionProvider>;
}

function AppRoutes() {
  const { token, isAuthenticated, user, logout } = useAuth();
  const location = useLocation();
  const role = user?.role;
  const defaultRoute = getDefaultRouteForRole(role);
  const canOpenOrgAnalytics = hasOrgAnalyticsAccess(role);
  const canManageCompetitions = hasCompetitionsManagementAccess(role);
  const canOpenMcp = hasMcpAccess(role);
  const canOpenHr = hasHrWorkspaceAccess(role);
  const isHrWorkspaceTab = ['/hr', '/hr/staffing', '/hr/competencies', '/hr/employees', '/hr/roadmaps'].includes(location.pathname);
  const transitionKey = location.pathname.startsWith('/assistant')
    ? '/assistant'
    : isHrWorkspaceTab
      ? '/hr'
      : location.pathname;

  if (!isAuthenticated) {
    return (
      <div className="platform-route-transition platform-route-transition--auth" key={location.pathname}>
        <Routes location={location}>
          <Route path="/login" element={<AuthPage />} />
          <Route path="*" element={<Navigate to="/login" replace />} />
        </Routes>
      </div>
    );
  }

  return (
    <>
      <Navbar />
      <div className="app-route-shell">
        <div className="platform-route-transition" key={transitionKey}>
          <Routes location={location}>
            <Route path="/" element={role && role !== 'user' ? <Navigate to={defaultRoute} replace /> : <HomePage />} />
            <Route path="/login" element={<Navigate to={defaultRoute} replace />} />
            <Route path="/leaderboards" element={<LeaderboardsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route
              path="/statistics"
              element={
                role === 'user'
                  ? <EmployeeStatisticsPage key={user.id} />
                  : canOpenOrgAnalytics
                    ? <StatisticsPage />
                    : user
                      ? <Navigate to={defaultRoute} replace />
                      : null
              }
            />
            <Route path="/tasks/:taskId" element={<TaskDetailsPage />} />
            <Route
              path="/roadmap"
              element={
                role === 'user'
                  ? <EmployeeRoadmapPage />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/manager"
              element={
                canManageCompetitions
                  ? <ManagerPage />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/admin"
              element={
                role === 'admin'
                  ? <AdminPage />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr"
              element={
                canOpenHr
                  ? <Navigate to="/hr/staffing" replace />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/staffing"
              element={
                canOpenHr
                  ? <HrWorkspacePage tab="staffing" />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/staffing/:roleId/compare"
              element={
                canOpenHr
                  ? <HrRoleComparisonPage />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/staffing/:roleId/compare/:userId"
              element={
                canOpenHr
                  ? <HrRoleCandidateDetailPage />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/competencies"
              element={
                canOpenHr
                  ? <HrWorkspacePage tab="competencies" />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/employees"
              element={
                canOpenHr
                  ? <HrWorkspacePage tab="employees" />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/employees/:userId"
              element={<HrEmployeeProfilePage />}
            />
            <Route
              path="/hr/roadmaps"
              element={
                canOpenHr
                  ? <HrWorkspacePage tab="roadmaps" />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route
              path="/hr/roadmaps/:planId"
              element={
                canOpenHr
                  ? <HrRoadmapDetailPage />
                  : user
                    ? <Navigate to={defaultRoute} replace />
                    : null
              }
            />
            <Route path="/agent" element={<VoiceAgentPage />} />
            <Route
              path="/assistant/*"
              element={
                canOpenMcp || !user
                  ? (
                    <McpApp
                      platformToken={token}
                      isPlatformAuthenticated={isAuthenticated}
                      onAuthExpired={logout}
                    />
                  )
                  : <Navigate to={defaultRoute} replace />
              }
            />
            <Route path="*" element={<Navigate to={defaultRoute} replace />} />
          </Routes>
        </div>
      </div>
    </>
  );
}

function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <AppToaster />
        <Router>
          <SessionRoutes />
        </Router>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
