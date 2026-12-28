export const ROLE_LABELS = {
  admin: 'Администратор',
  hr: 'HR',
  manager: 'Руководитель',
  user: 'Сотрудник',
  guest: 'Гость',
};

export const getRoleLabel = (role) => ROLE_LABELS[role] || role || 'Сотрудник';

export const getDefaultRouteForRole = (role) => {
  if (role === 'admin') return '/admin';
  if (role === 'hr') return '/hr/staffing';
  if (role === 'manager') return '/manager';
  return '/';
};

export const hasOrgAnalyticsAccess = (role) => role === 'admin' || role === 'hr' || role === 'manager';

export const hasMcpAccess = (role) => role === 'admin' || role === 'hr' || role === 'manager';

export const hasCompetitionsManagementAccess = (role) => role === 'admin' || role === 'manager';

export const hasHrWorkspaceAccess = (role) => role === 'admin' || role === 'hr' || role === 'manager';

export const canEditHrCatalog = (role) => role === 'admin' || role === 'hr';

export const getNavMenuKeysForRole = (role) => {
  if (role === 'admin') return ['admin', 'hr', 'manager', 'leaderboards', 'statistics', 'assistant', 'agent'];
  if (role === 'hr') return ['hr', 'statistics', 'assistant', 'agent', 'leaderboards'];
  if (role === 'manager') return ['manager', 'hr', 'leaderboards', 'statistics', 'assistant', 'agent'];
  return ['home', 'roadmap', 'leaderboards', 'statistics', 'agent'];
};

export const canAccessRoute = (role, pathname) => {
  if (!role) return false;
  if (pathname === '/') return role === 'user';
  if (pathname === '/roadmap' || pathname.startsWith('/roadmap/')) return role === 'user';
  if (pathname === '/admin' || pathname.startsWith('/admin/')) return role === 'admin';
  if (pathname === '/hr' || pathname.startsWith('/hr/')) return hasHrWorkspaceAccess(role);
  if (pathname === '/manager' || pathname.startsWith('/manager/')) return hasCompetitionsManagementAccess(role);
  if (pathname === '/assistant' || pathname.startsWith('/assistant/')) return hasMcpAccess(role);
  if (pathname === '/agent' || pathname.startsWith('/agent/')) return true;
  if (pathname === '/statistics' || pathname.startsWith('/statistics/')) {
    return role === 'user' || hasOrgAnalyticsAccess(role);
  }
  if (pathname === '/leaderboards' || pathname.startsWith('/leaderboards/')) {
    return role === 'user' || hasOrgAnalyticsAccess(role);
  }
  if (pathname === '/profile' || pathname.startsWith('/tasks/')) return true;
  return false;
};
