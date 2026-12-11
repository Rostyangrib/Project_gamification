import React, { useState, useEffect, useMemo, useCallback, useRef } from 'react';
import { useGSAP } from '@gsap/react';
import gsap from 'gsap';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import { useApi } from '../api/client.js';
import { getStatusStyle } from '../utils/taskStatusSemantics.js';
import { getDefaultRouteForRole } from '../utils/roles.js';
import {
  BuildingIcon,
  UsersIcon,
  TrophyIcon,
  TagIcon,
  WorkflowIcon,
  SearchIcon,
  PlusIcon,
  EditIcon,
  TrashIcon,
  CheckIcon,
  CloseIcon,
  RefreshIcon,
  ShieldIcon,
  CopyIcon,
  AlertTriangleIcon,
  ChevronIcon,
  SettingsIcon,
} from '../components/DashboardIcons.jsx';
import hrStyles from '../styles/HrWorkspace.module.css';
import adminStyles from '../styles/AdminWorkspace.module.css';

// Хук доступности для модальных окон: блокировка скролла body и обработка клавиши Escape
const useModalA11y = (isOpen, onClose) => {
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
      }
    };

    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    window.addEventListener('keydown', handleKeyDown);

    return () => {
      document.body.style.overflow = originalOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, onClose]);
};

// Конфигурация ролей с контрастным фирменным акцентом (WCAG AA: #c9351b на #fff6f3 дает 4.92:1)
const ROLE_CONFIG = {
  admin: {
    label: 'Администратор',
    badgeClass: 'bg-[#fff6f3] text-[#c9351b] border-[#f04a2d]/30 dark:bg-[#3b2928]/70 dark:text-[#ff785f] dark:border-[#ff785f]/40',
    avatarBg: 'bg-[#f04a2d] text-white',
    icon: ShieldIcon,
  },
  hr: {
    label: 'HR',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-200 dark:bg-sky-950/50 dark:text-sky-300 dark:border-sky-800',
    avatarBg: 'bg-sky-600 text-white',
    icon: UsersIcon,
  },
  manager: {
    label: 'Руководитель',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800',
    avatarBg: 'bg-emerald-600 text-white',
    icon: TrophyIcon,
  },
  user: {
    label: 'Сотрудник',
    badgeClass: 'bg-slate-50 text-slate-700 border-slate-200 dark:bg-slate-800/70 dark:text-slate-300 dark:border-slate-700',
    avatarBg: 'bg-slate-600 text-white',
    icon: UsersIcon,
  },
};

const USERS_PER_PAGE = 15;

const AdminPage = () => {
  const { isAuthenticated, user } = useAuth();
  const api = useApi();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const pageRef = useRef(null);
  const contentRef = useRef(null);

  // Синхронизация активной вкладки с URL: 'company' | 'users' | 'rewards' | 'tags' | 'statuses'
  const activeTab = useMemo(() => {
    const tab = searchParams.get('tab');
    if (['company', 'users', 'rewards', 'tags', 'statuses'].includes(tab)) {
      return tab;
    }
    return 'company';
  }, [searchParams]);

  const setActiveTab = useCallback((newTab) => {
    setSearchParams({ tab: newTab });
  }, [setSearchParams]);

  // Данные
  const [departments, setDepartments] = useState([]);
  const [departmentSearch, setDepartmentSearch] = useState('');
  const [rewardTypes, setRewardTypes] = useState([]);
  const [tags, setTags] = useState([]);
  const [taskStatuses, setTaskStatuses] = useState([]);
  const [allUsers, setAllUsers] = useState([]);

  // Состояния загрузки
  const [loading, setLoading] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);

  // Уведомления (Toast)
  const [toast, setToast] = useState(null);

  // Поиск и фильтры пользователей
  const [userSearchText, setUserSearchText] = useState('');
  const [userRoleFilter, setUserRoleFilter] = useState('all');
  const [userSortBy, setUserSortBy] = useState('name_asc');
  const [copiedEmailId, setCopiedEmailId] = useState(null);
  const [userPage, setUserPage] = useState(1);

  // Поиск справочников
  const [rewardSearch, setRewardSearch] = useState('');
  const [tagSearch, setTagSearch] = useState('');
  const [statusSearch, setStatusSearch] = useState('');

  // Модальные окна
  const [modalState, setModalState] = useState(null);

  // Инлайн-редактирование тега
  const [inlineEditingTag, setInlineEditingTag] = useState(null);

  // Диалог подтверждения удаления
  const [confirmDialog, setConfirmDialog] = useState(null);

  // Доступность диалога удаления
  useModalA11y(Boolean(confirmDialog), () => {
    if (!actionLoading) setConfirmDialog(null);
  });

  useGSAP(() => {
    if (!isAuthenticated || user?.role !== 'admin' || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    if (!contentRef.current) return;
    gsap.fromTo(
      contentRef.current,
      { autoAlpha: 0 },
      { autoAlpha: 1, duration: 0.25, ease: 'power2.out', clearProps: 'opacity,visibility' }
    );
  }, { scope: pageRef, dependencies: [isAuthenticated, user?.role] });

  const showToast = (type, message) => {
    setToast({ type, message });
    setTimeout(() => {
      setToast((prev) => (prev?.message === message ? null : prev));
    }, 3500);
  };

  useEffect(() => {
    document.title = 'Панель администратора | Геймификация';
    if (!isAuthenticated) {
      navigate('/login');
      return;
    }
    if (user?.role !== 'admin') {
      navigate(getDefaultRouteForRole(user?.role), { replace: true });
      return;
    }
    loadAllData();
  }, [isAuthenticated, user, navigate]);

  const loadAllData = async () => {
    try {
      setLoading(true);
      const [departmentsData, rewardTypesData, tagsData, taskStatusesData, usersData] = await Promise.all([
        api.get('/departments').catch(() => []),
        api.get('/reward-types'),
        api.get('/tags'),
        api.get('/task-statuses'),
        api.get('/users'),
      ]);
      setDepartments(departmentsData || []);
      setRewardTypes(rewardTypesData || []);
      setTags(tagsData || []);
      setTaskStatuses(taskStatusesData || []);
      setAllUsers(usersData || []);
    } catch (err) {
      console.error('Ошибка загрузки данных:', err);
      showToast('error', 'Не удалось загрузить системные данные');
    } finally {
      setLoading(false);
    }
  };

  // ================= DEPARTMENTS CRUD =================
  const handleSaveDepartment = async (formData) => {
    try {
      setActionLoading(true);
      const payload = {
        name: formData.name.trim(),
        manager_id: formData.manager_id ? Number(formData.manager_id) : null,
      };
      if (modalState?.type === 'edit_department') {
        await api.put(`/admin/departments/${formData.id}`, payload);
        showToast('success', `Подразделение «${payload.name}» обновлено`);
      } else {
        await api.post('/admin/departments', payload);
        showToast('success', `Подразделение «${payload.name}» создано`);
      }
      setModalState(null);
      await loadAllData();
    } catch (err) {
      showToast('error', err.message || 'Не удалось сохранить подразделение');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteDepartment = (dept) => {
    setConfirmDialog({
      title: 'Удалить подразделение?',
      message: `Удалить подразделение «${dept.name}»? У привязанных сотрудников (${dept.employees_count || 0}) поле подразделения будет очищено.`,
      confirmLabel: 'Удалить подразделение',
      danger: true,
      onConfirm: async () => {
        try {
          setActionLoading(true);
          await api.delete(`/admin/departments/${dept.id}`);
          showToast('success', 'Подразделение удалено');
          await loadAllData();
        } catch (err) {
          showToast('error', err.message || 'Не удалось удалить подразделение');
        } finally {
          setActionLoading(false);
          setConfirmDialog(null);
        }
      },
    });
  };

  // ================= REWARD TYPES CRUD =================
  const handleSaveRewardType = async (formData) => {
    try {
      setActionLoading(true);
      if (modalState?.type === 'edit_reward') {
        await api.put(`/reward-types/${formData.id}`, {
          code: formData.code.trim(),
          name: formData.name.trim(),
          description: formData.description?.trim() || null,
        });
        showToast('success', `Тип награды «${formData.name}» обновлен`);
      } else {
        await api.post('/reward-types', {
          code: formData.code.trim(),
          name: formData.name.trim(),
          description: formData.description?.trim() || null,
        });
        showToast('success', `Тип награды «${formData.name}» успешно создан`);
      }
      setModalState(null);
      await loadAllData();
    } catch (err) {
      showToast('error', err.message || 'Ошибка сохранения типа награды');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteRewardType = (rt) => {
    setConfirmDialog({
      title: 'Удалить тип награды?',
      message: `Вы собираетесь удалить тип награды «${rt.name}» (${rt.code}). Это действие необратимо.`,
      confirmLabel: 'Удалить',
      danger: true,
      onConfirm: async () => {
        try {
          setActionLoading(true);
          await api.delete(`/reward-types/${rt.id}`);
          showToast('success', 'Тип награды удалён');
          await loadAllData();
        } catch (err) {
          showToast('error', err.message || 'Не удалось удалить тип награды');
        } finally {
          setActionLoading(false);
          setConfirmDialog(null);
        }
      },
    });
  };

  // ================= TAGS CRUD =================
  const handleUpdateTagInline = async (tagId, newName) => {
    if (!newName.trim()) return;
    try {
      setActionLoading(true);
      await api.put(`/tags/${tagId}`, { name: newName.trim() });
      showToast('success', 'Тег успешно обновлён');
      setInlineEditingTag(null);
      await loadAllData();
    } catch (err) {
      showToast('error', err.message || 'Не удалось обновить тег');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteTag = (tag) => {
    setConfirmDialog({
      title: 'Удалить тег?',
      message: `Удалить тег «${tag.name}»? Все привязки этого тега к задачам будут также удалены.`,
      confirmLabel: 'Удалить тег',
      danger: true,
      onConfirm: async () => {
        try {
          setActionLoading(true);
          await api.delete(`/tags/${tag.id}`);
          showToast('success', 'Тег удалён');
          await loadAllData();
        } catch (err) {
          showToast('error', err.message || 'Не удалось удалить тег');
        } finally {
          setActionLoading(false);
          setConfirmDialog(null);
        }
      },
    });
  };

  // ================= TASK STATUSES CRUD =================
  const handleSaveTaskStatus = async (formData) => {
    try {
      setActionLoading(true);
      if (modalState?.type === 'edit_status') {
        await api.put(`/task-statuses/${formData.id}`, {
          code: formData.code.trim(),
          name: formData.name.trim(),
        });
        showToast('success', `Статус «${formData.name}» обновлен`);
      } else {
        await api.post('/task-statuses', {
          code: formData.code.trim(),
          name: formData.name.trim(),
        });
        showToast('success', `Статус «${formData.name}» создан`);
      }
      setModalState(null);
      await loadAllData();
    } catch (err) {
      showToast('error', err.message || 'Ошибка сохранения статуса');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteTaskStatus = (statusItem) => {
    setConfirmDialog({
      title: 'Удалить статус задачи?',
      message: `Удалить статус «${statusItem.name}» (${statusItem.code})? Задачи с этим статусом могут потребовать переназначения.`,
      confirmLabel: 'Удалить статус',
      danger: true,
      onConfirm: async () => {
        try {
          setActionLoading(true);
          await api.delete(`/task-statuses/${statusItem.id}`);
          showToast('success', 'Статус задачи удалён');
          await loadAllData();
        } catch (err) {
          showToast('error', err.message || 'Не удалось удалить статус');
        } finally {
          setActionLoading(false);
          setConfirmDialog(null);
        }
      },
    });
  };

  // ================= USERS CRUD =================
  const handleSaveUser = async (formData) => {
    try {
      setActionLoading(true);
      const departmentId = formData.department_id ? Number(formData.department_id) : null;
      const managerId = formData.manager_id ? Number(formData.manager_id) : null;
      const position = formData.position?.trim() || null;

      if (modalState?.type === 'edit_user') {
        const payload = {
          first_name: formData.first_name.trim(),
          last_name: formData.last_name.trim(),
          email: formData.email.trim(),
          role: formData.role,
          department_id: departmentId,
          position,
          manager_id: managerId,
        };
        if (formData.password?.trim()) {
          payload.password = formData.password.trim();
        }
        await api.put(`/admin/users/${formData.id}`, payload);
        showToast('success', `Данные пользователя «${formData.first_name} ${formData.last_name}» обновлены`);
      } else {
        const createPayload = {
          first_name: formData.first_name.trim(),
          last_name: formData.last_name.trim(),
          username: formData.username.trim().toLowerCase(),
          email: formData.email.trim(),
          password: formData.password.trim(),
          role: formData.role || 'user',
          department_id: departmentId,
          position,
          manager_id: managerId,
        };
        await api.post('/users', createPayload);
        showToast('success', `Пользователь «${formData.first_name} ${formData.last_name}» успешно создан`);
      }
      setModalState(null);
      await loadAllData();
    } catch (err) {
      showToast('error', err.message || 'Ошибка сохранения пользователя');
    } finally {
      setActionLoading(false);
    }
  };

  const handleDeleteUser = (userItem) => {
    setConfirmDialog({
      title: 'Удалить пользователя?',
      message: `Вы уверены, что хотите удалить «${userItem.first_name} ${userItem.last_name}» (${userItem.email})? Все связанные задачи, награды и участие в соревнованиях будут безвозвратно удалены.`,
      confirmLabel: 'Удалить аккаунт',
      danger: true,
      onConfirm: async () => {
        try {
          setActionLoading(true);
          await api.delete(`/admin/users/${userItem.id}`);
          showToast('success', 'Пользователь успешно удалён');
          await loadAllData();
        } catch (err) {
          showToast('error', err.message || 'Не удалось удалить пользователя');
        } finally {
          setActionLoading(false);
          setConfirmDialog(null);
        }
      },
    });
  };

  const handleCopyEmail = (email, id) => {
    if (!email || !navigator.clipboard?.writeText) return;
    navigator.clipboard.writeText(email)
      .then(() => {
        setCopiedEmailId(id);
        setTimeout(() => setCopiedEmailId((prev) => (prev === id ? null : prev)), 2000);
      })
      .catch(() => undefined);
  };

  // Сброс страницы при смене фильтров
  useEffect(() => {
    setUserPage(1);
  }, [userSearchText, userRoleFilter, userSortBy]);

  const usersById = useMemo(() => {
    const map = new Map();
    allUsers.forEach((u) => map.set(u.id, u));
    return map;
  }, [allUsers]);

  const managerCandidates = useMemo(() => {
    const order = { manager: 1, admin: 2, hr: 3 };
    return allUsers
      .filter((u) => ['manager', 'admin', 'hr'].includes(u.role))
      .sort((a, b) => {
        const diff = (order[a.role] || 9) - (order[b.role] || 9);
        if (diff !== 0) return diff;
        return `${a.first_name} ${a.last_name}`.localeCompare(`${b.first_name} ${b.last_name}`, 'ru');
      });
  }, [allUsers]);

  const filteredDepartments = useMemo(() => {
    if (!departmentSearch.trim()) return departments;
    const q = departmentSearch.trim().toLowerCase();
    return departments.filter(
      (d) =>
        d.name.toLowerCase().includes(q) ||
        (d.manager_name || '').toLowerCase().includes(q)
    );
  }, [departments, departmentSearch]);

  // Фильтрация и сортировка пользователей
  const filteredUsers = useMemo(() => {
    let result = [...allUsers];

    if (userSearchText.trim()) {
      const q = userSearchText.trim().toLowerCase();
      result = result.filter((u) => {
        const full = `${u.first_name || ''} ${u.last_name || ''}`.toLowerCase();
        const email = (u.email || '').toLowerCase();
        const username = (u.username || '').toLowerCase();
        const dept = (u.department || '').toLowerCase();
        const pos = (u.position || '').toLowerCase();
        return full.includes(q) || email.includes(q) || username.includes(q) || dept.includes(q) || pos.includes(q);
      });
    }

    if (userRoleFilter !== 'all') {
      result = result.filter((u) => u.role === userRoleFilter);
    }

    result.sort((a, b) => {
      if (userSortBy === 'name_asc') {
        const nameA = `${a.first_name} ${a.last_name}`.toLowerCase();
        const nameB = `${b.first_name} ${b.last_name}`.toLowerCase();
        return nameA.localeCompare(nameB, 'ru');
      }
      if (userSortBy === 'name_desc') {
        const nameA = `${a.first_name} ${a.last_name}`.toLowerCase();
        const nameB = `${b.first_name} ${b.last_name}`.toLowerCase();
        return nameB.localeCompare(nameA, 'ru');
      }
      if (userSortBy === 'id_desc') {
        return (b.id || 0) - (a.id || 0);
      }
      if (userSortBy === 'role') {
        const order = { admin: 1, hr: 2, manager: 3, user: 4 };
        return (order[a.role] || 5) - (order[b.role] || 5);
      }
      return 0;
    });

    return result;
  }, [allUsers, userSearchText, userRoleFilter, userSortBy]);

  // Пагинация пользователей
  const totalUserPages = Math.ceil(filteredUsers.length / USERS_PER_PAGE) || 1;
  const safeUserPage = Math.min(userPage, totalUserPages);
  useEffect(() => {
    if (userPage > totalUserPages) setUserPage(totalUserPages);
  }, [userPage, totalUserPages]);
  const paginatedUsers = useMemo(() => {
    const start = (safeUserPage - 1) * USERS_PER_PAGE;
    return filteredUsers.slice(start, start + USERS_PER_PAGE);
  }, [filteredUsers, safeUserPage]);

  // Фильтры справочников
  const filteredRewardTypes = useMemo(() => {
    if (!rewardSearch.trim()) return rewardTypes;
    const q = rewardSearch.trim().toLowerCase();
    return rewardTypes.filter(
      (r) => r.name.toLowerCase().includes(q) || r.code.toLowerCase().includes(q) || (r.description || '').toLowerCase().includes(q)
    );
  }, [rewardTypes, rewardSearch]);

  const filteredTags = useMemo(() => {
    if (!tagSearch.trim()) return tags;
    const q = tagSearch.trim().toLowerCase();
    return tags.filter((t) => t.name.toLowerCase().includes(q));
  }, [tags, tagSearch]);

  const filteredStatuses = useMemo(() => {
    if (!statusSearch.trim()) return taskStatuses;
    const q = statusSearch.trim().toLowerCase();
    return taskStatuses.filter((s) => s.name.toLowerCase().includes(q) || s.code.toLowerCase().includes(q));
  }, [taskStatuses, statusSearch]);

  // Динамический пайплайн этапов задач (с учетом терминального wasted)
  const pipelineStatuses = useMemo(() => {
    if (!taskStatuses || taskStatuses.length === 0) {
      return [
        { code: 'todo', name: 'К выполнению' },
        { code: 'in_progress', name: 'В работе' },
        { code: 'hold done', name: 'Ожидает проверки' },
        { code: 'done', name: 'Выполнено' },
      ];
    }
    return [...taskStatuses].sort((a, b) => {
      const stepA = getStatusStyle(a.code).step || 99;
      const stepB = getStatusStyle(b.code).step || 99;
      return stepA - stepB;
    });
  }, [taskStatuses]);

  // Счётчики по ролям для фильтрации пользователей
  const roleStats = useMemo(() => {
    const counts = { admin: 0, hr: 0, manager: 0, user: 0 };
    allUsers.forEach((u) => {
      if (counts[u.role] !== undefined) counts[u.role] += 1;
      else counts.user += 1;
    });
    return counts;
  }, [allUsers]);

  if (!isAuthenticated || user?.role !== 'admin') {
    return null;
  }

  const adminTabs = [
    { key: 'company', label: 'Подразделения', count: departments.length },
    { key: 'users', label: 'Пользователи', count: allUsers.length },
    { key: 'rewards', label: 'Типы наград', count: rewardTypes.length },
    { key: 'tags', label: 'Теги компетенций', count: tags.length },
    { key: 'statuses', label: 'Статусы задач', count: taskStatuses.length },
  ];

  return (
    <div ref={pageRef} className={`${hrStyles.page} ${hrStyles.workspacePage}`}>
      {/* Toast Notification */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className="fixed top-5 right-5 z-50 flex items-center gap-3 px-4 py-3 rounded-xl shadow-xl border border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur-md transition-opacity duration-200"
        >
          <div
            className={`w-2.5 h-2.5 rounded-full ${
              toast.type === 'success' ? 'bg-emerald-500 ring-4 ring-emerald-500/20' : 'bg-rose-500 ring-4 ring-rose-500/20'
            }`}
          />
          <span className="text-sm font-medium text-slate-800 dark:text-slate-200">{toast.message}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 ml-2 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none rounded"
            aria-label="Закрыть уведомление"
          >
            <CloseIcon size={16} />
          </button>
        </div>
      )}

      {/* ================= FLUSH 2-TIER WORKSPACE HEADER ================= */}
      <header className={hrStyles.workspaceHeader}>
        <div className={hrStyles.workspaceTopRow}>
          <div className={hrStyles.workspaceTitleBlock}>
            <span className={hrStyles.workspaceBadge} aria-hidden="true">
              <SettingsIcon size={19} />
            </span>
            <div className={hrStyles.workspaceTitleCopy}>
              <h1 className={hrStyles.workspaceTitle}>Администрирование</h1>
            </div>
          </div>

          <div className={hrStyles.workspaceActions}>
            <button
              type="button"
              onClick={loadAllData}
              disabled={loading}
              className={hrStyles.secondaryBtn}
              title="Обновить данные"
              aria-label="Обновить системные данные"
            >
              <RefreshIcon size={15} className={loading ? 'animate-spin motion-reduce:animate-none' : ''} />
              <span>Обновить</span>
            </button>

            {activeTab === 'company' && (
              <button
                type="button"
                onClick={() => setModalState({ type: 'create_department', data: {} })}
                className={hrStyles.primaryBtn}
                aria-label="Создать новое подразделение"
              >
                <PlusIcon size={15} />
                <span>Новое подразделение</span>
              </button>
            )}

            {activeTab === 'users' && (
              <button
                type="button"
                onClick={() => setModalState({ type: 'create_user', data: {} })}
                className={hrStyles.primaryBtn}
                aria-label="Создать нового пользователя"
              >
                <PlusIcon size={15} />
                <span>Новый пользователь</span>
              </button>
            )}

            {activeTab === 'rewards' && (
              <button
                type="button"
                onClick={() => setModalState({ type: 'create_reward', data: {} })}
                className={hrStyles.primaryBtn}
                aria-label="Создать тип награды"
              >
                <PlusIcon size={15} />
                <span>Создать награду</span>
              </button>
            )}

            {activeTab === 'tags' && (
              <button
                type="button"
                onClick={() => setModalState({ type: 'create_tag', data: {} })}
                className={hrStyles.primaryBtn}
                aria-label="Создать новый тег"
              >
                <PlusIcon size={15} />
                <span>Создать тег</span>
              </button>
            )}

            {activeTab === 'statuses' && (
              <button
                type="button"
                onClick={() => setModalState({ type: 'create_status', data: {} })}
                className={hrStyles.primaryBtn}
                aria-label="Создать статус задачи"
              >
                <PlusIcon size={15} />
                <span>Новый статус</span>
              </button>
            )}
          </div>
        </div>

        <div className={hrStyles.workspaceTabsRow}>
          <nav
            role="tablist"
            aria-label="Разделы панели администратора"
            className={hrStyles.workspaceTabs}
          >
            {adminTabs.map((item) => {
              const isActive = activeTab === item.key;
              return (
                <button
                  key={item.key}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setActiveTab(item.key)}
                  className={`${hrStyles.workspaceTab} ${hrStyles.workspaceTabBtn} ${
                    isActive ? hrStyles.workspaceTabActive : ''
                  }`}
                >
                  <span>{item.label}</span>
                  <span className={hrStyles.workspaceTabCount}>{item.count}</span>
                </button>
              );
            })}
          </nav>

          {/* Inline section filters */}
          <div className={hrStyles.workspaceInlineFilters}>
            {activeTab === 'company' && (
              <div className={`${hrStyles.workspaceSearchWrap} ${adminStyles.adminSearchWrap}`}>
                <span className={hrStyles.searchIcon}>
                  <SearchIcon size={15} />
                </span>
                <input
                  type="search"
                  id="department-search-input"
                  className={`${hrStyles.input} ${hrStyles.workspaceSearchInput}`}
                  placeholder="Поиск подразделений..."
                  value={departmentSearch}
                  onChange={(e) => setDepartmentSearch(e.target.value)}
                  aria-label="Поиск подразделений"
                />
              </div>
            )}

            {activeTab === 'rewards' && (
              <div className={`${hrStyles.workspaceSearchWrap} ${adminStyles.adminSearchWrap}`}>
                <span className={hrStyles.searchIcon}>
                  <SearchIcon size={15} />
                </span>
                <input
                  type="search"
                  id="reward-search-input"
                  className={`${hrStyles.input} ${hrStyles.workspaceSearchInput}`}
                  placeholder="Поиск наград..."
                  value={rewardSearch}
                  onChange={(e) => setRewardSearch(e.target.value)}
                  aria-label="Поиск типов наград по названию, коду или описанию"
                />
              </div>
            )}

            {activeTab === 'tags' && (
              <div className={`${hrStyles.workspaceSearchWrap} ${adminStyles.adminSearchWrap}`}>
                <span className={hrStyles.searchIcon}>
                  <SearchIcon size={15} />
                </span>
                <input
                  type="search"
                  id="tag-filter-input"
                  className={`${hrStyles.input} ${hrStyles.workspaceSearchInput}`}
                  placeholder="Поиск тегов..."
                  value={tagSearch}
                  onChange={(e) => setTagSearch(e.target.value)}
                  aria-label="Поиск тегов компетенций"
                />
              </div>
            )}

            {activeTab === 'statuses' && (
              <div className={`${hrStyles.workspaceSearchWrap} ${adminStyles.adminSearchWrap}`}>
                <span className={hrStyles.searchIcon}>
                  <SearchIcon size={15} />
                </span>
                <input
                  type="search"
                  id="status-search-input"
                  className={`${hrStyles.input} ${hrStyles.workspaceSearchInput}`}
                  placeholder="Поиск статусов..."
                  value={statusSearch}
                  onChange={(e) => setStatusSearch(e.target.value)}
                  aria-label="Поиск статусов задач"
                />
              </div>
            )}
          </div>
        </div>
      </header>

      <div ref={contentRef} className={hrStyles.workspaceBody}>
        {/* ================= TAB 0: ПОДРАЗДЕЛЕНИЯ ================= */}
        {activeTab === 'company' && (
          <section className={hrStyles.profileTabPane} aria-label="Подразделения">
            <div className={hrStyles.profileTabScroll}>
              {filteredDepartments.length === 0 ? (
                <div className={hrStyles.emptyState}>
                  <p className={hrStyles.emptyText}>
                    {departmentSearch
                      ? 'По заданному запросу подразделения не найдены.'
                      : 'Подразделения ещё не добавлены. Создайте отделы или цеха предприятия.'}
                  </p>
                  {departmentSearch && (
                    <button
                      type="button"
                      onClick={() => setDepartmentSearch('')}
                      className={hrStyles.secondaryBtn}
                    >
                      Сбросить поиск
                    </button>
                  )}
                </div>
              ) : (
                <div className={hrStyles.tableScroll}>
                  <table className={`${hrStyles.dataTable} ${hrStyles.profileFullTable}`}>
                    <thead>
                      <tr>
                        <th><span className={hrStyles.colHeaderPill}>Подразделение / Цех</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Руководитель</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Сотрудников</span></th>
                        <th className={hrStyles.alignRight}><span className={hrStyles.colHeaderPill}>Действия</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredDepartments.map((dept) => (
                        <tr key={dept.id}>
                          <td>
                            <span className={hrStyles.cellPrimary}>{dept.name}</span>
                          </td>
                          <td>
                            {dept.manager_name ? (
                              <span className={adminStyles.adminManagerInline}>
                                <span className={`${hrStyles.staffingDot} ${hrStyles.dotGreen}`} aria-hidden="true" />
                                <span>{dept.manager_name}</span>
                              </span>
                            ) : (
                              <span className={adminStyles.adminMutedItalic}>Не назначен</span>
                            )}
                          </td>
                          <td>
                            <span className={adminStyles.adminCountPill}>
                              {dept.employees_count || 0}
                            </span>
                          </td>
                          <td className={hrStyles.alignRight}>
                            <div className={adminStyles.adminIconActionRow}>
                              <button
                                type="button"
                                onClick={() => setModalState({ type: 'edit_department', data: dept })}
                                className={hrStyles.iconBtn}
                                title="Редактировать подразделение"
                                aria-label={`Редактировать подразделение ${dept.name}`}
                              >
                                <EditIcon size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteDepartment(dept)}
                                className={hrStyles.dangerIconBtn}
                                title="Удалить подразделение"
                                aria-label={`Удалить подразделение ${dept.name}`}
                              >
                                <TrashIcon size={14} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}

        {/* ================= TAB 1: ПОЛЬЗОВАТЕЛИ (USER MANAGEMENT) ================= */}
        {activeTab === 'users' && (
          <section className={hrStyles.profileTabPane} aria-label="Управление пользователями">
            <div className={adminStyles.usersFilterBar}>
              <div className={adminStyles.usersFilterControls}>
                <div className={`${hrStyles.workspaceSearchWrap} ${adminStyles.usersSearchWrap}`}>
                  <span className={hrStyles.searchIcon}>
                    <SearchIcon size={15} />
                  </span>
                  <input
                    type="search"
                    id="user-search-input"
                    className={`${hrStyles.input} ${hrStyles.workspaceSearchInput}`}
                    placeholder="Поиск по имени, email, логину, отделу..."
                    value={userSearchText}
                    onChange={(e) => setUserSearchText(e.target.value)}
                    aria-label="Поиск пользователей по имени, фамилии, email, логину, отделу или должности"
                  />
                </div>

                <label htmlFor="user-role-filter" className="sr-only">Фильтр по ролям</label>
                <select
                  id="user-role-filter"
                  value={userRoleFilter}
                  onChange={(e) => setUserRoleFilter(e.target.value)}
                  className={`${hrStyles.select} ${hrStyles.workspaceFilterSelect} ${adminStyles.adminSelectCompact}`}
                >
                  <option value="all">Все роли ({allUsers.length})</option>
                  <option value="admin">Администраторы ({roleStats.admin})</option>
                  <option value="hr">HR ({roleStats.hr})</option>
                  <option value="manager">Руководители ({roleStats.manager})</option>
                  <option value="user">Сотрудники ({roleStats.user})</option>
                </select>

                <label htmlFor="user-sort-by" className="sr-only">Сортировка пользователей</label>
                <select
                  id="user-sort-by"
                  value={userSortBy}
                  onChange={(e) => setUserSortBy(e.target.value)}
                  className={`${hrStyles.select} ${hrStyles.workspaceFilterSelect} ${adminStyles.adminSelectCompact}`}
                >
                  <option value="name_asc">Имя (А → Я)</option>
                  <option value="name_desc">Имя (Я → А)</option>
                  <option value="role">По роли</option>
                  <option value="id_desc">Сначала новые</option>
                </select>
              </div>

              <span className={adminStyles.usersFilterMeta}>
                Найдено: <strong>{filteredUsers.length}</strong> из {allUsers.length}
              </span>
            </div>

            <div className={hrStyles.profileTabScroll}>
              {filteredUsers.length === 0 ? (
                <div className={hrStyles.emptyState}>
                  <p className={hrStyles.emptyText}>
                    {userSearchText || userRoleFilter !== 'all'
                      ? 'По заданным параметрам пользователи не найдены.'
                      : 'В системе пока нет зарегистрированных пользователей.'}
                  </p>
                  {(userSearchText || userRoleFilter !== 'all') && (
                    <button
                      type="button"
                      onClick={() => {
                        setUserSearchText('');
                        setUserRoleFilter('all');
                      }}
                      className={hrStyles.secondaryBtn}
                    >
                      Сбросить фильтры
                    </button>
                  )}
                </div>
              ) : (
                <div className={hrStyles.tableScroll}>
                  <table className={`${hrStyles.dataTable} ${hrStyles.profileFullTable}`}>
                    <thead>
                      <tr>
                        <th><span className={hrStyles.colHeaderPill}>Пользователь</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Email</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Подразделение и должность</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Роль в системе</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Moodle ID</span></th>
                        <th className={hrStyles.alignRight}><span className={hrStyles.colHeaderPill}>Действия</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {paginatedUsers.map((u) => {
                        const roleConf = ROLE_CONFIG[u.role] || ROLE_CONFIG.user;
                        const managerObj = u.manager_id ? usersById.get(u.manager_id) : null;
                        const managerName = managerObj
                          ? `${managerObj.first_name || ''} ${managerObj.last_name || ''}`.trim() || managerObj.username
                          : null;
                        const initials =
                          [u.first_name, u.last_name]
                            .filter(Boolean)
                            .map((p) => p[0])
                            .join('')
                            .slice(0, 2)
                            .toUpperCase() || 'U';

                        return (
                          <tr key={u.id}>
                            <td>
                              <div className={adminStyles.adminUserCell}>
                                <div className={`${adminStyles.adminUserAvatar} ${roleConf.avatarBg}`}>
                                  {initials}
                                </div>
                                <div className={adminStyles.adminUserCopy}>
                                  <span className={hrStyles.cellPrimary}>
                                    {u.first_name} {u.last_name}
                                  </span>
                                  <span className={adminStyles.adminUserHandle}>
                                    @{u.username || `user_${u.id}`}
                                  </span>
                                </div>
                              </div>
                            </td>

                            <td>
                              <div className={adminStyles.adminEmailInline}>
                                <span className={adminStyles.adminEmailText} title={u.email}>
                                  {u.email}
                                </span>
                                <button
                                  type="button"
                                  onClick={() => handleCopyEmail(u.email, u.id)}
                                  className={adminStyles.adminCopyBtn}
                                  title="Копировать email"
                                  aria-label={`Копировать email ${u.email}`}
                                >
                                  {copiedEmailId === u.id ? (
                                    <CheckIcon size={13} className="text-emerald-500" />
                                  ) : (
                                    <CopyIcon size={13} />
                                  )}
                                </button>
                              </div>
                            </td>

                            <td>
                              <span className={hrStyles.cellPrimary}>
                                {u.department || <span className={adminStyles.adminMutedItalic}>Отдел не указан</span>}
                              </span>
                              {(u.position || managerName) && (
                                <span className={hrStyles.cellSecondary}>
                                  {[u.position, managerName ? `Рук.: ${managerName}` : null].filter(Boolean).join(' · ')}
                                </span>
                              )}
                            </td>

                            <td>
                              <span
                                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${roleConf.badgeClass}`}
                              >
                                <span className="w-1.5 h-1.5 rounded-full bg-current" />
                                {roleConf.label}
                              </span>
                            </td>

                            <td>
                              {u.moodle_id ? (
                                <span className={adminStyles.adminMonoPill}>#{u.moodle_id}</span>
                              ) : (
                                <span className={adminStyles.adminMutedItalic}>Не привязан</span>
                              )}
                            </td>

                            <td className={hrStyles.alignRight}>
                              <div className={adminStyles.adminIconActionRow}>
                                <button
                                  type="button"
                                  onClick={() => setModalState({ type: 'edit_user', data: u })}
                                  className={hrStyles.iconBtn}
                                  title="Редактировать пользователя"
                                  aria-label={`Редактировать пользователя ${u.first_name} ${u.last_name}`}
                                >
                                  <EditIcon size={14} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteUser(u)}
                                  className={hrStyles.dangerIconBtn}
                                  title="Удалить пользователя"
                                  aria-label={`Удалить пользователя ${u.first_name} ${u.last_name}`}
                                >
                                  <TrashIcon size={14} />
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {filteredUsers.length > USERS_PER_PAGE && (
              <div className={adminStyles.paginationBar}>
                <div>
                  Показано{' '}
                  <strong>
                    {(userPage - 1) * USERS_PER_PAGE + 1}–
                    {Math.min(userPage * USERS_PER_PAGE, filteredUsers.length)}
                  </strong>{' '}
                  из <strong>{filteredUsers.length}</strong> пользователей
                </div>
                <div className={adminStyles.paginationControls}>
                  <button
                    type="button"
                    onClick={() => setUserPage((p) => Math.max(1, p - 1))}
                    disabled={userPage <= 1}
                    className={`${hrStyles.secondaryBtn} ${hrStyles.secondaryBtnSm}`}
                    aria-label="Предыдущая страница пользователей"
                  >
                    <ChevronIcon direction="left" size={14} />
                    <span>Назад</span>
                  </button>
                  <span>
                    Стр. <strong>{userPage}</strong> из <strong>{totalUserPages}</strong>
                  </span>
                  <button
                    type="button"
                    onClick={() => setUserPage((p) => Math.min(totalUserPages, p + 1))}
                    disabled={userPage >= totalUserPages}
                    className={`${hrStyles.secondaryBtn} ${hrStyles.secondaryBtnSm}`}
                    aria-label="Следующая страница пользователей"
                  >
                    <span>Вперед</span>
                    <ChevronIcon direction="right" size={14} />
                  </button>
                </div>
              </div>
            )}
          </section>
        )}

        {/* ================= TAB 2: ТИПЫ НАГРАД (REWARD TYPES) ================= */}
        {activeTab === 'rewards' && (
          <section className={hrStyles.profileTabPane} aria-label="Типы наград">
            <div className={hrStyles.profileTabScroll}>
              {filteredRewardTypes.length === 0 ? (
                <div className={hrStyles.emptyState}>
                  <p className={hrStyles.emptyText}>
                    {rewardSearch
                      ? 'По заданному запросу типы наград не найдены.'
                      : 'Создайте первый тип награды для геймификации достижений сотрудников.'}
                  </p>
                  {rewardSearch ? (
                    <button
                      type="button"
                      onClick={() => setRewardSearch('')}
                      className={hrStyles.secondaryBtn}
                    >
                      Сбросить поиск
                    </button>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setModalState({ type: 'create_reward', data: {} })}
                      className={hrStyles.primaryBtn}
                    >
                      <PlusIcon size={15} />
                      <span>Создать тип награды</span>
                    </button>
                  )}
                </div>
              ) : (
                <div className={adminStyles.canvasArea}>
                  <div className={adminStyles.rewardsGrid}>
                    {filteredRewardTypes.map((rt) => (
                      <div
                        key={rt.id}
                        className="bg-white dark:bg-slate-900 rounded-xl border border-slate-200/90 dark:border-slate-800 p-4 shadow-sm hover:border-slate-300 dark:hover:border-slate-700 transition-colors duration-150 flex flex-col justify-between group"
                      >
                        <div>
                          <div className="flex items-start justify-between gap-3">
                            <div className="flex items-center gap-2.5">
                              <div className="w-9 h-9 rounded-lg bg-amber-50 dark:bg-amber-950/40 text-amber-500 border border-amber-200/70 dark:border-amber-800/40 flex items-center justify-center shrink-0">
                                <TrophyIcon size={18} />
                              </div>
                              <div>
                                <h3 className="text-sm font-bold text-slate-900 dark:text-white leading-snug">
                                  {rt.name}
                                </h3>
                                <span className="font-mono text-[11px] text-slate-600 dark:text-slate-400 bg-slate-100 dark:bg-slate-800 px-1.5 py-0.5 rounded border border-slate-200 dark:border-slate-700">
                                  {rt.code}
                                </span>
                              </div>
                            </div>

                            <div className="flex items-center gap-1 opacity-80 group-hover:opacity-100 transition-opacity duration-150">
                              <button
                                type="button"
                                onClick={() => setModalState({ type: 'edit_reward', data: rt })}
                                className="p-1.5 rounded-lg text-slate-500 hover:text-[#f04a2d] hover:bg-[#f04a2d]/10 dark:text-slate-400 dark:hover:text-[#ff785f] dark:hover:bg-[#f04a2d]/20 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
                                title="Редактировать"
                                aria-label={`Редактировать тип награды ${rt.name}`}
                              >
                                <EditIcon size={14} />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteRewardType(rt)}
                                className="p-1.5 rounded-lg text-slate-500 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40 dark:text-slate-400 dark:hover:text-rose-400 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-rose-500/40 focus-visible:outline-none"
                                title="Удалить"
                                aria-label={`Удалить тип награды ${rt.name}`}
                              >
                                <TrashIcon size={14} />
                              </button>
                            </div>
                          </div>

                          <div className="mt-3 text-xs text-slate-600 dark:text-slate-400 line-clamp-3 min-h-[36px]">
                            {rt.description || (
                              <span className="text-slate-500 dark:text-slate-400 italic">
                                Описание не указано
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="mt-4 pt-3 border-t border-slate-100 dark:border-slate-800/80 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
                          <span>ID: <code className="font-mono text-slate-700 dark:text-slate-300">#{rt.id}</code></span>
                          <span className="font-mono px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                            {rt.code}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </section>
        )}

        {/* ================= TAB 3: ТЕГИ (TAGS & SKILLS) ================= */}
        {activeTab === 'tags' && (
          <section className={hrStyles.profileTabPane} aria-label="Теги компетенций">
            <div className={hrStyles.profileTabScroll}>
              <div className={adminStyles.canvasArea}>
                <div className={adminStyles.tagsHeaderRow}>
                  <h2 className={adminStyles.tagsHeaderTitle}>
                    <TagIcon size={16} className="text-cyan-600 dark:text-cyan-400" />
                    <span>Справочник тегов задач и компетенций</span>
                  </h2>
                  <span className={adminStyles.tagsMeta}>
                    Всего: {filteredTags.length}
                  </span>
                </div>

                {filteredTags.length === 0 ? (
                  <div className={hrStyles.emptyState}>
                    <p className={hrStyles.emptyText}>
                      {tagSearch ? 'По заданному запросу теги не найдены.' : 'Теги ещё не созданы.'}
                    </p>
                    {tagSearch && (
                      <button
                        type="button"
                        onClick={() => setTagSearch('')}
                        className={hrStyles.secondaryBtn}
                      >
                        Сбросить поиск
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-2.5">
                    {filteredTags.map((tag) => {
                      const isInlineEditing = inlineEditingTag?.id === tag.id;

                      if (isInlineEditing) {
                        return (
                          <div
                            key={tag.id}
                            className="inline-flex items-center gap-1.5 p-1 rounded-lg border border-[#f04a2d] bg-[#f04a2d]/5 dark:bg-[#f04a2d]/10"
                          >
                            <input
                              type="text"
                              value={inlineEditingTag.name}
                              onChange={(e) =>
                                setInlineEditingTag({ ...inlineEditingTag, name: e.target.value })
                              }
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') handleUpdateTagInline(tag.id, inlineEditingTag.name);
                                if (e.key === 'Escape') setInlineEditingTag(null);
                              }}
                              autoFocus
                              className="px-2 py-1 text-xs rounded bg-white dark:bg-slate-800 border border-[#f04a2d]/40 text-slate-900 dark:text-white focus:outline-none w-32"
                              aria-label={`Редактирование тега ${tag.name}`}
                            />
                            <button
                              type="button"
                              onClick={() => handleUpdateTagInline(tag.id, inlineEditingTag.name)}
                              className="p-1 rounded text-emerald-600 hover:bg-emerald-100 dark:hover:bg-emerald-950 focus-visible:ring-2 focus-visible:ring-emerald-500/40 focus-visible:outline-none"
                              title="Сохранить"
                              aria-label={`Сохранить тег ${tag.name}`}
                            >
                              <CheckIcon size={14} />
                            </button>
                            <button
                              type="button"
                              onClick={() => setInlineEditingTag(null)}
                              className="p-1 rounded text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-700 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
                              title="Отмена"
                              aria-label="Отменить редактирование тега"
                            >
                              <CloseIcon size={14} />
                            </button>
                          </div>
                        );
                      }

                      return (
                        <div
                          key={tag.id}
                          className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50/80 dark:bg-slate-800/50 text-slate-800 dark:text-slate-200 text-xs font-medium hover:border-cyan-400 dark:hover:border-cyan-600 transition-colors duration-150 group"
                        >
                          <span className="w-1.5 h-1.5 rounded-full bg-cyan-500 shrink-0" />
                          <span>{tag.name}</span>

                          <div className="flex items-center gap-1 ml-1 opacity-0 group-hover:opacity-100 transition-opacity duration-150">
                            <button
                              type="button"
                              onClick={() => setInlineEditingTag({ id: tag.id, name: tag.name })}
                              className="text-slate-400 hover:text-[#f04a2d] dark:hover:text-[#ff785f] p-0.5 rounded focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
                              title="Переименовать"
                              aria-label={`Переименовать тег ${tag.name}`}
                            >
                              <EditIcon size={12} />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteTag(tag)}
                              className="text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 p-0.5 rounded focus-visible:ring-2 focus-visible:ring-rose-500/40 focus-visible:outline-none"
                              title="Удалить"
                              aria-label={`Удалить тег ${tag.name}`}
                            >
                              <TrashIcon size={12} />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </section>
        )}

        {/* ================= TAB 4: СТАТУСЫ ЗАДАЧ ================= */}
        {activeTab === 'statuses' && (
          <section className={hrStyles.profileTabPane} aria-label="Статусы задач">
            <div className={hrStyles.profileTabScroll}>
              {/* Preserved Visual Workflow Journey Cards — flush edge-to-edge */}
              <div className={adminStyles.pipelineSection}>
                <div className={adminStyles.pipelineHead}>
                  <h2 className={adminStyles.pipelineTitle}>
                    <WorkflowIcon size={16} />
                    <span>Жизненный цикл задачи</span>
                  </h2>
                  <p className={adminStyles.pipelineHint}>
                    Порядок переходов задачи от создания до закрытия
                  </p>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                  {pipelineStatuses.map((step, idx) => {
                    const style = getStatusStyle(step.code);

                    return (
                      <div
                        key={step.id || step.code}
                        className={`p-3.5 rounded-xl border relative ${style.bg} ${style.border} transition-colors duration-150`}
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300">
                            {style.step ? `Этап ${style.step}` : `Шаг ${idx + 1}`}
                          </span>
                          <span className={`w-2 h-2 rounded-full ${style.dot}`} />
                        </div>
                        <div className="font-semibold text-xs text-slate-900 dark:text-white">
                          {step.name}
                        </div>
                        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-1 line-clamp-2">
                          {style.desc}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Full-bleed Statuses Table */}
              {filteredStatuses.length === 0 ? (
                <div className={hrStyles.emptyState}>
                  <p className={hrStyles.emptyText}>По заданному запросу статусы не найдены.</p>
                  {statusSearch && (
                    <button
                      type="button"
                      onClick={() => setStatusSearch('')}
                      className={hrStyles.secondaryBtn}
                    >
                      Сбросить поиск
                    </button>
                  )}
                </div>
              ) : (
                <div className={hrStyles.tableScroll}>
                  <table className={`${hrStyles.dataTable} ${hrStyles.profileFullTable}`}>
                    <thead>
                      <tr>
                        <th><span className={hrStyles.colHeaderPill}>Статус</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Код</span></th>
                        <th><span className={hrStyles.colHeaderPill}>Описание</span></th>
                        <th className={hrStyles.alignRight}><span className={hrStyles.colHeaderPill}>Действия</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredStatuses.map((st) => {
                        const style = getStatusStyle(st.code);

                        return (
                          <tr key={st.id}>
                            <td>
                              <span
                                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${style.bg} ${style.border} ${style.text}`}
                              >
                                <span className={`w-1.5 h-1.5 rounded-full ${style.dot}`} />
                                {st.name}
                              </span>
                            </td>

                            <td>
                              <span className={adminStyles.adminMonoPill}>{st.code}</span>
                            </td>

                            <td>{style.desc}</td>

                            <td className={hrStyles.alignRight}>
                              <div className={adminStyles.adminIconActionRow}>
                                <button
                                  type="button"
                                  onClick={() => setModalState({ type: 'edit_status', data: st })}
                                  className={hrStyles.iconBtn}
                                  title="Редактировать статус"
                                  aria-label={`Редактировать статус ${st.name}`}
                                >
                                  <EditIcon size={14} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleDeleteTaskStatus(st)}
                                  className={hrStyles.dangerIconBtn}
                                  title="Удалить статус"
                                  aria-label={`Удалить статус ${st.name}`}
                                >
                                  <TrashIcon size={14} />
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </section>
        )}
      </div>

      {/* ================= MODAL: DEPARTMENT FORM (CREATE / EDIT) ================= */}
      {modalState && (modalState.type === 'create_department' || modalState.type === 'edit_department') && (
        <DepartmentModal
          isOpen={true}
          isEdit={modalState.type === 'edit_department'}
          initialData={modalState.data || {}}
          managers={managerCandidates}
          loading={actionLoading}
          onClose={() => setModalState(null)}
          onSave={handleSaveDepartment}
        />
      )}

      {/* ================= MODAL: USER FORM (CREATE / EDIT) ================= */}
      {modalState && (modalState.type === 'create_user' || modalState.type === 'edit_user') && (
        <UserModal
          isOpen={true}
          isEdit={modalState.type === 'edit_user'}
          initialData={modalState.data || {}}
          departments={departments}
          managers={managerCandidates}
          loading={actionLoading}
          onClose={() => setModalState(null)}
          onSave={handleSaveUser}
        />
      )}

      {/* ================= MODAL: REWARD TYPE FORM (CREATE / EDIT) ================= */}
      {modalState && (modalState.type === 'create_reward' || modalState.type === 'edit_reward') && (
        <RewardTypeModal
          isOpen={true}
          isEdit={modalState.type === 'edit_reward'}
          initialData={modalState.data || {}}
          loading={actionLoading}
          onClose={() => setModalState(null)}
          onSave={handleSaveRewardType}
        />
      )}

      {/* ================= MODAL: TASK STATUS FORM (CREATE / EDIT) ================= */}
      {modalState && (modalState.type === 'create_status' || modalState.type === 'edit_status') && (
        <TaskStatusModal
          isOpen={true}
          isEdit={modalState.type === 'edit_status'}
          initialData={modalState.data || {}}
          loading={actionLoading}
          onClose={() => setModalState(null)}
          onSave={handleSaveTaskStatus}
        />
      )}

      {/* ================= MODAL: TAG FORM (CREATE) ================= */}
      {modalState?.type === 'create_tag' && (
        <TagModal
          isOpen={true}
          loading={actionLoading}
          onClose={() => setModalState(null)}
          onSave={async (name) => {
            try {
              setActionLoading(true);
              await api.post('/tags', { name });
              showToast('success', `Тег «${name}» успешно создан`);
              setModalState(null);
              await loadAllData();
            } catch (err) {
              showToast('error', err.message || 'Не удалось создать тег');
            } finally {
              setActionLoading(false);
            }
          }}
        />
      )}

      {/* ================= MODAL: DESTRUCTIVE CONFIRMATION DIALOG ================= */}
      {confirmDialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200"
          onClick={(e) => {
            if (e.target === e.currentTarget && !actionLoading) setConfirmDialog(null);
          }}
          role="alertdialog"
          aria-modal="true"
          aria-labelledby="confirm-dialog-title"
          aria-describedby="confirm-dialog-desc"
        >
          <div className="bg-white dark:bg-slate-900 rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200 dark:border-slate-800 scale-100 transition-colors duration-150">
            <div className="flex items-start gap-3.5">
              <div className="w-10 h-10 rounded-xl bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-400 flex items-center justify-center shrink-0 border border-rose-200 dark:border-rose-900/50">
                <AlertTriangleIcon size={20} />
              </div>
              <div className="flex-1">
                <h3 id="confirm-dialog-title" className="text-base font-bold text-slate-900 dark:text-white">
                  {confirmDialog.title}
                </h3>
                <p id="confirm-dialog-desc" className="text-xs text-slate-600 dark:text-slate-400 mt-2 leading-relaxed">
                  {confirmDialog.message}
                </p>
              </div>
            </div>

            <div className="mt-6 flex items-center justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setConfirmDialog(null)}
                disabled={actionLoading}
                className="px-4 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
              >
                Отмена
              </button>
              <button
                type="button"
                onClick={confirmDialog.onConfirm}
                disabled={actionLoading}
                className="px-4 py-2 text-xs font-bold rounded-lg bg-rose-600 hover:bg-rose-700 text-white shadow-sm transition-colors duration-150 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-rose-500/40 focus-visible:outline-none"
              >
                {actionLoading ? 'Удаление...' : confirmDialog.confirmLabel || 'Подтвердить'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

// ================= DIALOG SUBCOMPONENTS =================

// 0. Модальное окно подразделения
const DepartmentModal = ({ isOpen, isEdit, initialData = {}, managers = [], loading, onClose, onSave }) => {
  const [name, setName] = useState(initialData.name || '');
  const [managerId, setManagerId] = useState(initialData.manager_id ? String(initialData.manager_id) : '');

  useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    onSave({
      id: initialData.id,
      name,
      manager_id: managerId ? Number(managerId) : null,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="department-modal-title"
    >
      <div className="bg-white dark:bg-slate-900 rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200 dark:border-slate-800 transition-colors duration-150">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[#f04a2d]/10 dark:bg-[#f04a2d]/20 text-[#f04a2d] dark:text-[#ff785f] flex items-center justify-center">
              <BuildingIcon size={18} />
            </div>
            <h3 id="department-modal-title" className="text-base font-bold text-slate-900 dark:text-white">
              {isEdit ? 'Редактирование подразделения' : 'Новое подразделение'}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            aria-label="Закрыть окно подразделения"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 mt-4">
          <div>
            <label htmlFor="dept-modal-name" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Название подразделения / цеха *
            </label>
            <input
              type="text"
              id="dept-modal-name"
              required
              maxLength={120}
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Например: Сборочный цех №1, Отдел продаж, ИТ"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div>
            <label htmlFor="dept-modal-manager" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Руководитель подразделения
            </label>
            <select
              id="dept-modal-manager"
              value={managerId}
              onChange={(e) => setManagerId(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            >
              <option value="">Не назначен</option>
              {managers.map((mgr) => (
                <option key={mgr.id} value={String(mgr.id)}>
                  {mgr.first_name} {mgr.last_name} ({ROLE_CONFIG[mgr.role]?.label || mgr.role})
                </option>
              ))}
            </select>
          </div>

          <div className="mt-6 flex items-center justify-end gap-2.5 pt-4 border-t border-slate-100 dark:border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-[#f04a2d] hover:bg-[#dc3e23] active:bg-[#c9351b] text-white shadow-sm transition-colors duration-150 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            >
              {loading ? 'Сохранение...' : isEdit ? 'Сохранить' : 'Создать подразделение'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

// 1. Модальное окно пользователя
const UserModal = ({ isOpen, isEdit, initialData = {}, departments = [], managers = [], loading, onClose, onSave }) => {
  const [firstName, setFirstName] = useState(initialData.first_name || '');
  const [lastName, setLastName] = useState(initialData.last_name || '');
  const [username, setUsername] = useState(initialData.username || '');
  const [email, setEmail] = useState(initialData.email || '');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [role, setRole] = useState(initialData.role || 'user');
  const [departmentId, setDepartmentId] = useState(initialData.department_id ? String(initialData.department_id) : '');
  const [position, setPosition] = useState(initialData.position || '');
  const [managerId, setManagerId] = useState(initialData.manager_id ? String(initialData.manager_id) : '');

  useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const availableManagers = managers.filter((m) => m.id !== initialData.id);

  const handleDepartmentChange = (nextDeptId) => {
    const prevDept = departments.find((d) => String(d.id) === departmentId);
    const nextDept = departments.find((d) => String(d.id) === nextDeptId);
    setDepartmentId(nextDeptId);
    if (
      nextDept?.manager_id &&
      nextDept.manager_id !== initialData.id &&
      (!managerId || (prevDept?.manager_id && managerId === String(prevDept.manager_id)))
    ) {
      setManagerId(String(nextDept.manager_id));
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    onSave({
      id: initialData.id,
      first_name: firstName,
      last_name: lastName,
      username,
      email,
      password,
      role,
      department_id: departmentId ? Number(departmentId) : null,
      position,
      manager_id: managerId ? Number(managerId) : null,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="user-modal-title"
    >
      <div className="bg-white dark:bg-slate-900 rounded-2xl max-w-lg w-full max-h-[90vh] overflow-y-auto p-6 shadow-2xl border border-slate-200 dark:border-slate-800 transition-colors duration-150">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-[#f04a2d]/10 dark:bg-[#f04a2d]/20 text-[#f04a2d] dark:text-[#ff785f] flex items-center justify-center">
              <UsersIcon size={18} />
            </div>
            <h3 id="user-modal-title" className="text-base font-bold text-slate-900 dark:text-white">
              {isEdit ? 'Редактирование пользователя' : 'Новый пользователь'}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            aria-label="Закрыть окно пользователя"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 mt-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="user-modal-firstname" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Имя *
              </label>
              <input
                type="text"
                id="user-modal-firstname"
                name="firstName"
                autoComplete="given-name"
                required
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                placeholder="Иван"
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
              />
            </div>
            <div>
              <label htmlFor="user-modal-lastname" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Фамилия *
              </label>
              <input
                type="text"
                id="user-modal-lastname"
                name="lastName"
                autoComplete="family-name"
                required
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                placeholder="Иванов"
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
              />
            </div>
          </div>

          {!isEdit && (
            <div>
              <label htmlFor="user-modal-username" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Логин (Username) *
              </label>
              <input
                type="text"
                id="user-modal-username"
                name="username"
                autoComplete="username"
                spellCheck={false}
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="ivanov"
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white font-mono focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
              />
              <p className="text-[10px] text-slate-500 dark:text-slate-400 mt-1">
                Только строчные латинские буквы, цифры и символы _ - . @
              </p>
            </div>
          )}

          <div>
            <label htmlFor="user-modal-email" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Email *
            </label>
            <input
              type="email"
              id="user-modal-email"
              name="email"
              autoComplete="email"
              spellCheck={false}
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="user@enterprise.com"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div>
            <label htmlFor="user-modal-password" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              {isEdit ? 'Новый пароль (оставьте пустым, чтобы не менять)' : 'Пароль *'}
            </label>
            <div className="relative">
              <input
                type={showPassword ? 'text' : 'password'}
                id="user-modal-password"
                name="password"
                autoComplete="new-password"
                spellCheck={false}
                required={!isEdit}
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={isEdit ? 'Оставьте пустым для сохранения' : 'Минимум 6 символов'}
                className="w-full pl-3 pr-14 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[11px] font-medium text-slate-500 dark:text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 px-1.5 py-0.5 rounded"
                aria-label={showPassword ? 'Скрыть символы пароля' : 'Показать символы пароля'}
              >
                {showPassword ? 'Скрыть' : 'Показать'}
              </button>
            </div>
          </div>

          <div>
            <label htmlFor="user-modal-role" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Системная роль *
            </label>
            <select
              id="user-modal-role"
              name="role"
              value={role}
              onChange={(e) => setRole(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            >
              <option value="user">Сотрудник: выполнение задач, участие в соревнованиях</option>
              <option value="manager">Руководитель: соревнования, задачи, статистика команды, MCP</option>
              <option value="hr">HR: аналитика по компании, сигналы, MCP-ассистент и Moodle</option>
              <option value="admin">Администратор: полный доступ к предприятию, ролям и справочникам</option>
            </select>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="user-modal-department" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Подразделение / Цех
              </label>
              <select
                id="user-modal-department"
                name="department_id"
                value={departmentId}
                onChange={(e) => handleDepartmentChange(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
              >
                <option value="">Не указано</option>
                {departments.map((dept) => (
                  <option key={dept.id} value={String(dept.id)}>
                    {dept.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="user-modal-position" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
                Должность
              </label>
              <input
                type="text"
                id="user-modal-position"
                name="position"
                maxLength={120}
                value={position}
                onChange={(e) => setPosition(e.target.value)}
                placeholder="Например: Инженер-технолог"
                className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
              />
            </div>
          </div>

          <div>
            <label htmlFor="user-modal-manager" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Руководитель
            </label>
            <select
              id="user-modal-manager"
              name="manager_id"
              value={managerId}
              onChange={(e) => setManagerId(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            >
              <option value="">Не назначен</option>
              {availableManagers.map((mgr) => (
                <option key={mgr.id} value={String(mgr.id)}>
                  {mgr.first_name} {mgr.last_name} ({ROLE_CONFIG[mgr.role]?.label || mgr.role})
                </option>
              ))}
            </select>
          </div>

          <div className="mt-6 flex items-center justify-end gap-2.5 pt-4 border-t border-slate-100 dark:border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-[#f04a2d] hover:bg-[#dc3e23] active:bg-[#c9351b] text-white shadow-sm transition-colors duration-150 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            >
              {loading ? 'Сохранение...' : isEdit ? 'Сохранить изменения' : 'Создать пользователя'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

// 2. Модальное окно типа награды
const RewardTypeModal = ({ isOpen, isEdit, initialData = {}, loading, onClose, onSave }) => {
  const [code, setCode] = useState(initialData.code || '');
  const [name, setName] = useState(initialData.name || '');
  const [description, setDescription] = useState(initialData.description || '');

  useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    onSave({
      id: initialData.id,
      code,
      name,
      description,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="reward-modal-title"
    >
      <div className="bg-white dark:bg-slate-900 rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200 dark:border-slate-800 transition-colors duration-150">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-amber-50 dark:bg-amber-950/50 text-amber-500 flex items-center justify-center">
              <TrophyIcon size={18} />
            </div>
            <h3 id="reward-modal-title" className="text-base font-bold text-slate-900 dark:text-white">
              {isEdit ? 'Редактировать тип награды' : 'Новый тип награды'}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            aria-label="Закрыть окно типа награды"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 mt-4">
          <div>
            <label htmlFor="reward-modal-code" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Системный код (Code / ID) *
            </label>
            <input
              type="text"
              id="reward-modal-code"
              name="code"
              autoComplete="off"
              spellCheck={false}
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g. bonus1, kpi_achieved"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white font-mono focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div>
            <label htmlFor="reward-modal-name" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Название награды *
            </label>
            <input
              type="text"
              id="reward-modal-name"
              name="name"
              autoComplete="off"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Бонус за перевыполнение KPI"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div>
            <label htmlFor="reward-modal-description" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Описание (опционально)
            </label>
            <textarea
              id="reward-modal-description"
              name="description"
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Подробное описание критериев получения награды..."
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div className="mt-6 flex items-center justify-end gap-2.5 pt-4 border-t border-slate-100 dark:border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-[#f04a2d] hover:bg-[#dc3e23] active:bg-[#c9351b] text-white shadow-sm transition-colors duration-150 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            >
              {loading ? 'Сохранение...' : isEdit ? 'Сохранить изменения' : 'Создать'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

// 3. Модальное окно статуса задачи
const TaskStatusModal = ({ isOpen, isEdit, initialData = {}, loading, onClose, onSave }) => {
  const [code, setCode] = useState(initialData.code || '');
  const [name, setName] = useState(initialData.name || '');

  useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    onSave({
      id: initialData.id,
      code,
      name,
    });
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="status-modal-title"
    >
      <div className="bg-white dark:bg-slate-900 rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200 dark:border-slate-800 transition-colors duration-150">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
              <WorkflowIcon size={18} />
            </div>
            <h3 id="status-modal-title" className="text-base font-bold text-slate-900 dark:text-white">
              {isEdit ? 'Редактировать статус задачи' : 'Новый статус задачи'}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            aria-label="Закрыть окно статуса"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 mt-4">
          <div>
            <label htmlFor="status-modal-code" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Код статуса *
            </label>
            <input
              type="text"
              id="status-modal-code"
              name="code"
              autoComplete="off"
              spellCheck={false}
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="например, in_progress, review, done"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white font-mono focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div>
            <label htmlFor="status-modal-name" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Отображаемое название *
            </label>
            <input
              type="text"
              id="status-modal-name"
              name="name"
              autoComplete="off"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="В работе"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div className="mt-6 flex items-center justify-end gap-2.5 pt-4 border-t border-slate-100 dark:border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-[#f04a2d] hover:bg-[#dc3e23] active:bg-[#c9351b] text-white shadow-sm transition-colors duration-150 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            >
              {loading ? 'Сохранение...' : isEdit ? 'Сохранить изменения' : 'Создать'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

// 4. Модальное окно тега
const TagModal = ({ isOpen, loading, onClose, onSave }) => {
  const [name, setName] = useState('');

  useModalA11y(isOpen, onClose);

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    onSave(name.trim());
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-900/60 backdrop-blur-sm transition-opacity duration-200"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="tag-modal-title"
    >
      <div className="bg-white dark:bg-slate-900 rounded-2xl max-w-md w-full p-6 shadow-2xl border border-slate-200 dark:border-slate-800 transition-colors duration-150">
        <div className="flex items-center justify-between pb-4 border-b border-slate-100 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-cyan-50 dark:bg-cyan-950/50 text-cyan-600 dark:text-cyan-400 flex items-center justify-center">
              <TagIcon size={18} />
            </div>
            <h3 id="tag-modal-title" className="text-base font-bold text-slate-900 dark:text-white">
              Создать тег компетенции
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            aria-label="Закрыть окно создания тега"
          >
            <CloseIcon size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 mt-4">
          <div>
            <label htmlFor="tag-modal-name" className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1">
              Название тега *
            </label>
            <input
              type="text"
              id="tag-modal-name"
              name="name"
              autoComplete="off"
              required
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. SoftSkills, Leadership, Frontend"
              className="w-full px-3 py-2 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50/50 dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-[#f04a2d]/20 focus:border-[#f04a2d] transition-colors duration-150"
            />
          </div>

          <div className="mt-6 flex items-center justify-end gap-2.5 pt-4 border-t border-slate-100 dark:border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-slate-400/40 focus-visible:outline-none"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={loading || !name.trim()}
              className="px-4 py-2 text-xs font-bold rounded-lg bg-[#f04a2d] hover:bg-[#dc3e23] active:bg-[#c9351b] text-white shadow-sm transition-colors duration-150 disabled:opacity-50 focus-visible:ring-2 focus-visible:ring-[#f04a2d]/40 focus-visible:outline-none"
            >
              {loading ? 'Создание...' : 'Создать тег'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

export default AdminPage;
