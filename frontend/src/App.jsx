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
import McpApp from './mcp/App.tsx';
import { ChatSessionProvider } from './mcp/context/ChatSessionContext.tsx';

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
  const managementHome = user?.role === 'manager' || user?.role === 'admin';
  const defaultRoute = managementHome ? '/manager' : '/';
  const transitionKey = location.pathname.startsWith('/assistant') ? '/assistant' : location.pathname;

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
            <Route path="/" element={managementHome ? <Navigate to="/manager" replace /> : <HomePage />} />
            <Route path="/login" element={<Navigate to={defaultRoute} replace />} />
            <Route path="/leaderboards" element={<LeaderboardsPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route
              path="/statistics"
              element={
                user?.role === 'user'
                  ? <EmployeeStatisticsPage key={user.id} />
                  : managementHome
                    ? <StatisticsPage />
                    : user
                      ? <Navigate to="/" replace />
                      : null
              }
            />
            <Route path="/tasks/:taskId" element={<TaskDetailsPage />} />
            <Route path="/manager" element={<ManagerPage />} />
            <Route path="/admin" element={<AdminPage />} />
            <Route
              path="/assistant/*"
              element={
                <McpApp
                  platformToken={token}
                  isPlatformAuthenticated={isAuthenticated}
                  onAuthExpired={logout}
                />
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
