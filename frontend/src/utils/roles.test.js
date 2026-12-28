import test from 'node:test';
import assert from 'node:assert/strict';
import {
  canAccessRoute,
  canEditHrCatalog,
  getDefaultRouteForRole,
  getNavMenuKeysForRole,
  getRoleLabel,
  hasCompetitionsManagementAccess,
  hasHrWorkspaceAccess,
  hasMcpAccess,
  hasOrgAnalyticsAccess,
} from './roles.js';

test('default landing route is separated across all 4 roles', () => {
  assert.equal(getDefaultRouteForRole('admin'), '/admin');
  assert.equal(getDefaultRouteForRole('hr'), '/hr/staffing');
  assert.equal(getDefaultRouteForRole('manager'), '/manager');
  assert.equal(getDefaultRouteForRole('user'), '/');
  assert.equal(getDefaultRouteForRole(undefined), '/');
});

test('sidebar menu items show only role-appropriate sections', () => {
  assert.deepEqual(getNavMenuKeysForRole('admin'), ['admin', 'hr', 'manager', 'leaderboards', 'statistics', 'assistant', 'agent']);
  assert.deepEqual(getNavMenuKeysForRole('hr'), ['hr', 'statistics', 'assistant', 'agent', 'leaderboards']);
  assert.deepEqual(getNavMenuKeysForRole('manager'), ['manager', 'hr', 'leaderboards', 'statistics', 'assistant', 'agent']);
  assert.deepEqual(getNavMenuKeysForRole('user'), ['home', 'roadmap', 'leaderboards', 'statistics', 'agent']);
});

test('route access and capability helpers enforce 4-role boundaries', () => {
  assert.equal(hasMcpAccess('hr'), true);
  assert.equal(hasMcpAccess('manager'), true);
  assert.equal(hasMcpAccess('admin'), true);
  assert.equal(hasMcpAccess('user'), false);

  assert.equal(hasOrgAnalyticsAccess('hr'), true);
  assert.equal(hasCompetitionsManagementAccess('hr'), false);
  assert.equal(hasCompetitionsManagementAccess('manager'), true);

  assert.equal(hasHrWorkspaceAccess('admin'), true);
  assert.equal(hasHrWorkspaceAccess('hr'), true);
  assert.equal(hasHrWorkspaceAccess('manager'), true);
  assert.equal(hasHrWorkspaceAccess('user'), false);

  assert.equal(canEditHrCatalog('admin'), true);
  assert.equal(canEditHrCatalog('hr'), true);
  assert.equal(canEditHrCatalog('manager'), false);
  assert.equal(canEditHrCatalog('user'), false);

  assert.equal(canAccessRoute('hr', '/hr'), true);
  assert.equal(canAccessRoute('hr', '/hr/staffing'), true);
  assert.equal(canAccessRoute('hr', '/hr/competencies'), true);
  assert.equal(canAccessRoute('hr', '/hr/employees/5'), true);
  assert.equal(canAccessRoute('manager', '/hr/employees'), true);
  assert.equal(canAccessRoute('user', '/hr/staffing'), false);
  for (const role of ['admin', 'hr', 'manager', 'user']) {
    assert.equal(canAccessRoute(role, '/hr/staffing/1/compare'), role !== 'user');
    assert.equal(canAccessRoute(role, '/hr/staffing/1/compare/2'), role !== 'user');
  }

  assert.equal(canAccessRoute('hr', '/assistant/chat'), true);
  assert.equal(canAccessRoute('hr', '/statistics'), true);
  assert.equal(canAccessRoute('hr', '/manager'), false);
  assert.equal(canAccessRoute('hr', '/admin'), false);
  assert.equal(canAccessRoute('manager', '/admin'), false);
  assert.equal(canAccessRoute('admin', '/admin'), true);
  assert.equal(canAccessRoute('user', '/'), true);
  assert.equal(canAccessRoute('user', '/roadmap'), true);
  assert.equal(canAccessRoute('hr', '/roadmap'), false);
  assert.equal(canAccessRoute('hr', '/hr/roadmaps'), true);
  assert.equal(canAccessRoute('manager', '/hr/roadmaps/12'), true);
  assert.equal(canAccessRoute('user', '/hr/roadmaps'), false);
  assert.equal(canAccessRoute('user', '/assistant'), false);
  for (const role of ['admin', 'hr', 'manager', 'user']) {
    assert.equal(canAccessRoute(role, '/agent'), true);
  }

  assert.equal(getRoleLabel('hr'), 'HR');
  assert.equal(getRoleLabel('manager'), 'Руководитель');
  assert.equal(getRoleLabel('admin'), 'Администратор');
  assert.equal(getRoleLabel('user'), 'Сотрудник');
});
