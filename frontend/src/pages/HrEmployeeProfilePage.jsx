import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, Navigate, useLocation, useParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import { API_BASE_URL, useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import {
  ArrowLeftIcon,
  BookIcon,
  CheckIcon,
  ChecklistIcon,
  ChevronIcon,
  ClockIcon,
  CloseIcon,
  DocumentIcon,
  DownloadIcon,
  EditIcon,
  PaperclipIcon,
  PlusIcon,
  RouteIcon,
  TrashIcon,
  UploadIcon,
} from '../components/DashboardIcons.jsx';
import CreateRoadmapDrawer from '../components/hr/CreateRoadmapDrawer.jsx';
import ProfileReadinessChart from '../components/hr/ProfileReadinessChart.jsx';
import RoadmapTimeline from '../components/hr/RoadmapTimeline.jsx';
import ConfirmDialog from '../mcp/components/ConfirmDialog.tsx';
import {
  canEditHrCatalog,
  getDefaultRouteForRole,
  hasHrWorkspaceAccess,
} from '../utils/roles.js';
import {
  calculateAgeFromIso,
  COMPETENCY_STATUS_LABELS,
  CRITERION_STATUS_LABELS,
  DOC_STATUS_LABELS,
  DOC_TYPE_LABELS,
  FORMAL_CHECK_STATUS_LABELS,
  formatCompetencyTitle,
  formatDateRu,
  getInitials,
  pluralizeRu,
} from '../utils/hrCompetencies.js';
import { ROADMAP_STATUS_LABELS, formatDateRangeRu } from '../utils/hrRoadmaps.js';
import styles from '../styles/HrWorkspace.module.css';

const CRITERION_ICONS = {
  moodle_course: BookIcon,
  project_task: ChecklistIcon,
  experience: ClockIcon,
  document: DocumentIcon,
};

const MOODLE_STATUS_LABELS = {
  completed: 'Завершён',
  in_progress: 'В процессе',
  started: 'В процессе',
  not_started: 'Не начат',
  enrolled: 'Назначен',
};

const PROFILE_TABS = [
  { key: 'overview', label: 'Главная' },
  { key: 'competencies', label: 'Компетенции' },
  { key: 'documents', label: 'Документы' },
  { key: 'moodle', label: 'Курсы Moodle' },
  { key: 'roadmap', label: 'Карта развития' },
];

const EMPTY_DOC_FORM = {
  title: '',
  doc_type: 'certificate',
  doc_number: '',
  issued_at: '',
  expires_at: '',
  verification_status: 'pending',
  notes: '',
};

const MAX_FILE_BYTES = 15 * 1024 * 1024;

const AVATAR_TONES = [
  '#2563eb',
  '#0f766e',
  '#c2410c',
  '#0369a1',
  '#b45309',
  '#15803d',
  '#334155',
  '#be123c',
];

function avatarColorFor(idOrName) {
  const str = String(idOrName ?? '');
  let hash = 0;
  for (let i = 0; i < str.length; i += 1) {
    hash = (hash * 31 + str.charCodeAt(i)) % 997;
  }
  return AVATAR_TONES[Math.abs(hash) % AVATAR_TONES.length];
}

function employeeInitials(emp) {
  if (emp?.first_name || emp?.last_name) {
    return getInitials(emp.first_name, emp.last_name, emp.name || emp.email);
  }
  const parts = String(emp?.name || '').trim().split(/\s+/);
  return getInitials(parts[0], parts[1], emp?.email);
}

function formatFileSize(bytes) {
  const num = Number(bytes);
  if (!Number.isFinite(num) || num <= 0) return '';
  if (num < 1024) return `${num} Б`;
  if (num < 1024 * 1024) return `${Math.round(num / 1024)} КБ`;
  return `${(num / (1024 * 1024)).toFixed(1).replace('.', ',')} МБ`;
}

function stripExtension(filename) {
  const name = String(filename || '').trim();
  const dotIdx = name.lastIndexOf('.');
  if (dotIdx <= 0) return name;
  return name.slice(0, dotIdx);
}

function DocStatusGlyph({ status }) {
  const label = DOC_STATUS_LABELS[status] || status || 'Неизвестно';
  let toneClass = styles.docStatusFail;
  let icon = <CloseIcon size={14} />;

  if (status === 'verified') {
    toneClass = styles.docStatusOk;
    icon = <CheckIcon size={14} />;
  } else if (status === 'pending') {
    toneClass = styles.docStatusPending;
    icon = (
      <svg
        width="14"
        height="14"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
        <line x1="12" y1="17" x2="12.01" y2="17" />
      </svg>
    );
  }

  return (
    <span className={styles.docStatusWrap} aria-label={label}>
      <span className={`${styles.docStatusCircle} ${toneClass}`} aria-hidden="true">
        {icon}
      </span>
      <span className={styles.docStatusTooltip} role="tooltip">
        {label}
      </span>
    </span>
  );
}

function ReadinessItemIcon({ state, label }) {
  if (state === 'done') {
    return (
      <span
        className={`${styles.readinessItemGlyph} ${styles.readinessItemGlyphDone}`}
        role="img"
        aria-label={label || 'Выполнено'}
      >
        <CheckIcon size={13} />
      </span>
    );
  }
  if (state === 'progress') {
    return (
      <span
        className={`${styles.readinessItemGlyph} ${styles.readinessItemGlyphProgress}`}
        role="img"
        aria-label={label || 'В процессе'}
      >
        <ClockIcon size={13} />
      </span>
    );
  }
  return (
    <span
      className={`${styles.readinessItemGlyph} ${styles.readinessItemGlyphFail}`}
      role="img"
      aria-label={label || 'Не выполнено'}
    >
      <CloseIcon size={13} />
    </span>
  );
}

function profileToForm(profile) {
  return {
    department_id: profile.department_id ?? '',
    staffing_role_id: profile.staffing_role_id ?? '',
    position: profile.position || '',
    manager_id: profile.manager_id ?? '',
    experience_years: profile.experience_years ?? '',
    birth_date: profile.birth_date ? String(profile.birth_date).slice(0, 10) : '',
    gender: profile.gender || '',
    education_level: profile.education_level || '',
    employment_started_at: profile.employment_started_at
      ? String(profile.employment_started_at).slice(0, 10)
      : '',
    hr_notes: profile.hr_notes || '',
  };
}

export default function HrEmployeeProfilePage() {
  const { userId } = useParams();
  const location = useLocation();
  const api = useApi();
  const { user, token } = useAuth();

  const role = user?.role;
  const canOpenDirectory = hasHrWorkspaceAccess(role);
  const canEdit = canEditHrCatalog(role);
  const isSelfUser = role === 'user' && String(user?.id) === String(userId);

  const [activeTab, setActiveTab] = useState('overview');
  const [profile, setProfile] = useState(null);
  const [profileForm, setProfileForm] = useState(null);
  const [departments, setDepartments] = useState([]);
  const [staffingRoles, setStaffingRoles] = useState([]);
  const [managersList, setManagersList] = useState([]);
  const [employeePlans, setEmployeePlans] = useState([]);
  const [activeRoadmapDetail, setActiveRoadmapDetail] = useState(null);
  const [roadmapDrawerOpen, setRoadmapDrawerOpen] = useState(false);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [savingProfile, setSavingProfile] = useState(false);
  const [updatingCriterionId, setUpdatingCriterionId] = useState(null);
  const [expandedComps, setExpandedComps] = useState({});

  const [docDrawerOpen, setDocDrawerOpen] = useState(false);
  const [editingDoc, setEditingDoc] = useState(null);
  const [docForm, setDocForm] = useState(EMPTY_DOC_FORM);
  const [docErrors, setDocErrors] = useState({});
  const [pendingFile, setPendingFile] = useState(null);
  const [removeExistingFile, setRemoveExistingFile] = useState(false);
  const [savingDoc, setSavingDoc] = useState(false);
  const [deleteDocTarget, setDeleteDocTarget] = useState(null);

  const [uploadingDocId, setUploadingDocId] = useState(null);
  const [downloadingDocId, setDownloadingDocId] = useState(null);
  const [stripDragging, setStripDragging] = useState(false);
  const [drawerDragging, setDrawerDragging] = useState(false);

  const quickUploadInputRef = useRef(null);
  const drawerFileInputRef = useRef(null);
  const rowAttachInputRef = useRef(null);
  const rowAttachDocIdRef = useRef(null);

  const fetchProfileOnly = useCallback(async () => {
    const data = await api.get(`/hr/employees/${userId}/profile`);
    setProfile(data);
    setProfileForm(profileToForm(data));
    return data;
  }, [api, userId]);

  const fetchRoadmapsForEmployee = useCallback(async () => {
    if (!canOpenDirectory) return;
    try {
      const plansData = await api.get(`/hr/roadmaps?user_id=${encodeURIComponent(userId)}`);
      const list = Array.isArray(plansData) ? plansData : [];
      setEmployeePlans(list);
      const activePlan = list.find((p) => p.status === 'active');
      if (activePlan) {
        const detail = await api.get(`/hr/roadmaps/${activePlan.id}`).catch(() => null);
        setActiveRoadmapDetail(detail);
      } else {
        setActiveRoadmapDetail(null);
      }
    } catch {
      setEmployeePlans([]);
      setActiveRoadmapDetail(null);
    }
  }, [api, userId, canOpenDirectory]);

  useEffect(() => {
    if (user && !canOpenDirectory && !isSelfUser) return undefined;
    let active = true;
    const loadAll = async () => {
      setLoading(true);
      setLoadError(null);
      try {
        const requests = [
          api.get(`/hr/employees/${userId}/profile`),
          api.get('/departments').catch(() => []),
          canOpenDirectory ? api.get('/hr/staffing-roles').catch(() => []) : Promise.resolve([]),
          canEdit ? api.get('/hr/employees').catch(() => []) : Promise.resolve([]),
          canOpenDirectory ? api.get(`/hr/roadmaps?user_id=${encodeURIComponent(userId)}`).catch(() => []) : Promise.resolve([]),
        ];
        const [profileData, deptsData, rolesData, empsData, plansData] = await Promise.all(requests);
        if (!active) return;

        setProfile(profileData);
        setProfileForm(profileToForm(profileData));
        setDepartments(Array.isArray(deptsData) ? deptsData : []);
        setStaffingRoles(Array.isArray(rolesData) ? rolesData : []);
        setManagersList(Array.isArray(empsData) ? empsData : []);
        const plansList = Array.isArray(plansData) ? plansData : [];
        setEmployeePlans(plansList);
        const activePlan = plansList.find((p) => p.status === 'active');
        if (activePlan) {
          api.get(`/hr/roadmaps/${activePlan.id}`).then((detail) => {
            if (active) setActiveRoadmapDetail(detail);
          }).catch(() => {
            if (active) setActiveRoadmapDetail(null);
          });
        } else {
          setActiveRoadmapDetail(null);
        }

        const initialExpanded = {};
        (profileData.competencies || []).forEach((comp, idx) => {
          initialExpanded[comp.competency_id] = idx < 4;
        });
        setExpandedComps(initialExpanded);
      } catch (error) {
        if (!active) return;
        setLoadError(error?.message || 'Не удалось загрузить профиль сотрудника');
      } finally {
        if (active) setLoading(false);
      }
    };
    loadAll();
    return () => {
      active = false;
    };
  }, [api, userId, user, canOpenDirectory, canEdit, isSelfUser]);

  useEffect(() => {
    if (profile?.name) {
      document.title = `${profile.name} | Кадры и роли`;
    }
  }, [profile?.name]);

  useEffect(() => {
    if (!docDrawerOpen) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (event) => {
      if (event.key === 'Escape' && !savingDoc) setDocDrawerOpen(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [docDrawerOpen, savingDoc]);

  const liveAge = useMemo(
    () => (profileForm?.birth_date ? calculateAgeFromIso(profileForm.birth_date) : null),
    [profileForm?.birth_date],
  );

  const managerOptions = useMemo(() => {
    const list = managersList.filter((item) => String(item.id) !== String(userId));
    if (
      profile?.manager_id &&
      !list.some((item) => item.id === profile.manager_id)
    ) {
      return [
        { id: profile.manager_id, name: profile.manager_name || `ID ${profile.manager_id}` },
        ...list,
      ];
    }
    return list;
  }, [managersList, profile, userId]);

  const formalCheckStats = useMemo(() => {
    const checks = Array.isArray(profile?.formal_checks) ? profile.formal_checks : [];
    const total = checks.length;
    const matched = checks.filter((c) => c.status === 'matched').length;
    const mismatch = checks.filter((c) => c.status === 'mismatch').length;
    const missing = total - matched - mismatch;
    const pct = total > 0 ? Math.round((matched / total) * 100) : null;
    return { checks, total, matched, mismatch, missing, pct };
  }, [profile?.formal_checks]);

  const competencyStats = useMemo(() => {
    const comps = Array.isArray(profile?.competencies) ? profile.competencies : [];
    const reached = comps.filter((c) => c.status === 'reached').length;
    const inProgress = comps.filter((c) => c.status === 'in_progress').length;
    const missing = comps.length - reached - inProgress;
    const allOpen = comps.length > 0 && comps.every((c) => Boolean(expandedComps[c.competency_id]));
    return { comps, reached, inProgress, missing, allOpen };
  }, [profile?.competencies, expandedComps]);

  const moodleStats = useMemo(() => {
    const courses = Array.isArray(profile?.moodle_courses) ? profile.moodle_courses : [];
    const completed = courses.filter(
      (c) => c.status === 'completed' || c.completed_at !== null || (c.progress ?? 0) >= 100,
    ).length;
    const inProgress = courses.length - completed;
    const withProgress = courses.filter((c) => c.progress !== null && c.progress !== undefined);
    const avgProgress =
      withProgress.length > 0
        ? Math.round(withProgress.reduce((sum, c) => sum + Number(c.progress || 0), 0) / withProgress.length)
        : null;
    return { courses, completed, inProgress, avgProgress };
  }, [profile?.moodle_courses]);

  if (user && !canOpenDirectory && !isSelfUser) {
    return <Navigate to={getDefaultRouteForRole(role)} replace />;
  }

  const uploadBinaryFile = async (docId, file) => {
    if (!file) return null;
    if (file.size > MAX_FILE_BYTES) {
      throw new Error('Размер файла превышает 15 МБ');
    }
    const headers = {
      'Content-Type': file.type || 'application/octet-stream',
      'X-File-Name': encodeURIComponent(file.name),
    };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    const response = await fetch(
      `${API_BASE_URL}/hr/employees/${userId}/documents/${docId}/file`,
      {
        method: 'POST',
        headers,
        body: file,
      },
    );
    if (!response.ok) {
      let message = 'Не удалось загрузить файл';
      try {
        const errData = await response.json();
        if (errData?.detail) message = String(errData.detail);
      } catch {
        // ignore parse errors
      }
      throw new Error(message);
    }
    return response.json();
  };

  const handleDownloadFile = async (doc) => {
    if (!doc?.has_file) return;
    setDownloadingDocId(doc.id);
    try {
      const headers = {};
      if (token) headers.Authorization = `Bearer ${token}`;
      const response = await fetch(
        `${API_BASE_URL}/hr/employees/${userId}/documents/${doc.id}/file`,
        { headers },
      );
      if (!response.ok) {
        throw new Error('Не удалось скачать файл документа');
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = doc.file_name || `${doc.title || 'document'}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      toast.error(error?.message || 'Не удалось скачать файл');
    } finally {
      setDownloadingDocId(null);
    }
  };

  const handleDirectRowAttach = async (event) => {
    const file = event.target.files?.[0];
    const targetDocId = rowAttachDocIdRef.current;
    event.target.value = '';
    rowAttachDocIdRef.current = null;
    if (!file || !targetDocId) return;

    setUploadingDocId(targetDocId);
    try {
      await uploadBinaryFile(targetDocId, file);
      await fetchProfileOnly();
      toast.success(`Файл «${file.name}» прикреплён`);
    } catch (error) {
      toast.error(error?.message || 'Не удалось загрузить файл');
    } finally {
      setUploadingDocId(null);
    }
  };

  const openAddDocDrawer = (preselectedFile = null) => {
    if (preselectedFile && preselectedFile.size > MAX_FILE_BYTES) {
      toast.error('Размер файла превышает 15 МБ');
      return;
    }
    setEditingDoc(null);
    setDocForm({
      ...EMPTY_DOC_FORM,
      title: preselectedFile ? stripExtension(preselectedFile.name) : '',
    });
    setPendingFile(preselectedFile || null);
    setRemoveExistingFile(false);
    setDocErrors({});
    setDocDrawerOpen(true);
  };

  const openEditDocDrawer = (doc) => {
    setEditingDoc(doc);
    setDocForm({
      title: doc.title || '',
      doc_type: doc.doc_type || 'certificate',
      doc_number: doc.doc_number || '',
      issued_at: doc.issued_at ? String(doc.issued_at).slice(0, 10) : '',
      expires_at: doc.expires_at ? String(doc.expires_at).slice(0, 10) : '',
      verification_status: doc.verification_status || 'pending',
      notes: doc.notes || '',
    });
    setPendingFile(null);
    setRemoveExistingFile(false);
    setDocErrors({});
    setDocDrawerOpen(true);
  };

  const handleRoleSelectChange = (newRoleIdStr) => {
    const newRoleId = newRoleIdStr === '' ? '' : Number(newRoleIdStr);
    const oldRole = staffingRoles.find((r) => String(r.id) === String(profileForm.staffing_role_id));
    const nextRole = staffingRoles.find((r) => String(r.id) === String(newRoleId));

    setProfileForm((prev) => {
      const next = { ...prev, staffing_role_id: newRoleIdStr };
      if (nextRole) {
        const currentPos = (prev.position || '').trim();
        if (!currentPos || (oldRole && currentPos === oldRole.title)) {
          next.position = nextRole.title;
        }
        if (prev.department_id === '' && nextRole.department_id) {
          next.department_id = String(nextRole.department_id);
        }
      }
      return next;
    });
  };

  const handleSaveProfile = async (event) => {
    event.preventDefault();
    if (!canEdit || !profileForm) return;

    const payload = {
      department_id: profileForm.department_id === '' ? null : Number(profileForm.department_id),
      staffing_role_id:
        profileForm.staffing_role_id === '' ? null : Number(profileForm.staffing_role_id),
      position: profileForm.position.trim() || null,
      manager_id: profileForm.manager_id === '' ? null : Number(profileForm.manager_id),
      experience_years:
        profileForm.experience_years === '' ? null : Number(profileForm.experience_years),
      birth_date: profileForm.birth_date || null,
      gender: profileForm.gender || null,
      education_level: profileForm.education_level.trim() || null,
      employment_started_at: profileForm.employment_started_at
        ? `${profileForm.employment_started_at}T00:00:00Z`
        : null,
      hr_notes: profileForm.hr_notes.trim(),
    };

    setSavingProfile(true);
    try {
      const updated = await api.put(`/hr/employees/${userId}/profile`, payload);
      setProfile(updated);
      setProfileForm(profileToForm(updated));
      setExpandedComps((prev) => {
        const next = { ...prev };
        (updated.competencies || []).forEach((comp) => {
          if (next[comp.competency_id] === undefined) next[comp.competency_id] = true;
        });
        return next;
      });
      toast.success('Кадровые данные сохранены');
    } catch (error) {
      toast.error(error?.message || 'Не удалось сохранить данные профиля');
    } finally {
      setSavingProfile(false);
    }
  };

  const handleSaveDoc = async (event) => {
    event.preventDefault();
    const errs = {};
    if (!docForm.title.trim()) errs.title = 'Укажите название документа';
    if (docForm.issued_at && docForm.expires_at && docForm.expires_at < docForm.issued_at) {
      errs.expires_at = 'Срок действия раньше даты выдачи';
    }
    if (Object.keys(errs).length > 0) {
      setDocErrors(errs);
      return;
    }

    const payload = {
      title: docForm.title.trim(),
      doc_type: docForm.doc_type,
      doc_number: docForm.doc_number.trim() || null,
      issued_at: docForm.issued_at || null,
      expires_at: docForm.expires_at || null,
      verification_status: docForm.verification_status,
      notes: docForm.notes.trim(),
    };

    setSavingDoc(true);
    try {
      let savedDoc;
      if (editingDoc) {
        savedDoc = await api.put(`/hr/employees/${userId}/documents/${editingDoc.id}`, payload);
      } else {
        savedDoc = await api.post(`/hr/employees/${userId}/documents`, payload);
      }

      if (pendingFile && savedDoc?.id) {
        await uploadBinaryFile(savedDoc.id, pendingFile);
      } else if (editingDoc?.has_file && removeExistingFile && savedDoc?.id) {
        await api.delete(`/hr/employees/${userId}/documents/${savedDoc.id}/file`);
      }

      await fetchProfileOnly();
      toast.success(editingDoc ? 'Документ обновлён' : 'Документ добавлен');
      setDocDrawerOpen(false);
    } catch (error) {
      toast.error(error?.message || 'Не удалось сохранить документ');
    } finally {
      setSavingDoc(false);
    }
  };

  const handleQuickVerifyDoc = async (doc) => {
    try {
      await api.put(`/hr/employees/${userId}/documents/${doc.id}`, {
        verification_status: 'verified',
      });
      await fetchProfileOnly();
      toast.success('Документ подтверждён');
    } catch (error) {
      toast.error(error?.message || 'Не удалось подтвердить документ');
    }
  };

  const handleConfirmDeleteDoc = async () => {
    if (!deleteDocTarget) return;
    const target = deleteDocTarget;
    setDeleteDocTarget(null);
    try {
      await api.delete(`/hr/employees/${userId}/documents/${target.id}`);
      await fetchProfileOnly();
      toast.success('Документ удалён');
    } catch (error) {
      toast.error(error?.message || 'Не удалось удалить документ');
    }
  };

  const handleCriterionUpdate = async (criterion, nextStatus, nextDocId) => {
    if (!canEdit) return;
    setUpdatingCriterionId(criterion.id);
    try {
      const updatedComp = await api.put(`/hr/employees/${userId}/criteria/${criterion.id}`, {
        status: nextStatus,
        document_id: nextDocId === '' || nextDocId === undefined ? null : nextDocId,
      });
      setProfile((prev) => {
        if (!prev) return prev;
        const nextComps = (prev.competencies || []).map((c) =>
          c.competency_id === updatedComp.competency_id ? updatedComp : c,
        );
        const roleComps = nextComps.filter((c) => c.is_required !== null);
        const reached = roleComps.filter((c) => c.status === 'reached').length;
        return {
          ...prev,
          competencies: nextComps,
          summary: {
            ...prev.summary,
            role_competencies_reached: reached,
            role_competencies_total: roleComps.length,
          },
        };
      });
    } catch (error) {
      toast.error(error?.message || 'Не удалось обновить статус условия');
    } finally {
      setUpdatingCriterionId(null);
    }
  };

  const toggleComp = (compId) => {
    setExpandedComps((prev) => ({ ...prev, [compId]: !prev[compId] }));
  };

  const toggleAllComps = () => {
    const nextState = !competencyStats.allOpen;
    const map = {};
    competencyStats.comps.forEach((c) => {
      map[c.competency_id] = nextState;
    });
    setExpandedComps(map);
  };

  const handlePickFileForDrawer = (file) => {
    if (!file) return;
    if (file.size > MAX_FILE_BYTES) {
      toast.error('Размер файла превышает 15 МБ');
      return;
    }
    setPendingFile(file);
    setRemoveExistingFile(false);
    setDocForm((prev) => ({
      ...prev,
      title: prev.title.trim() ? prev.title : stripExtension(file.name),
    }));
  };

  const backState = location.state;
  const customBackTo =
    typeof backState?.backTo === 'string' && backState.backTo.startsWith('/hr/')
      ? backState.backTo
      : null;
  const backLinkTo = customBackTo || (canOpenDirectory ? '/hr/employees' : '/profile');
  const backLinkLabel = customBackTo
    ? (backState?.backLabel || 'Назад')
    : (canOpenDirectory ? 'Сотрудники' : 'Профиль');

  if (loading) {
    return (
      <div className={`${styles.page} ${styles.workspacePage}`}>
        <header className={styles.workspaceHeader}>
          <div className={styles.workspaceTopRow}>
            <div className={styles.workspaceTitleBlock}>
              <Link to={backLinkTo} className={styles.profileBackBtn} aria-label={backLinkLabel}>
                <ArrowLeftIcon size={16} />
              </Link>
              <div className={styles.workspaceTitleCopy}>
                <h1 className={styles.workspaceTitle}>Профиль сотрудника</h1>
                <p className={styles.workspaceMeta}>Загрузка данных…</p>
              </div>
            </div>
          </div>
          <div className={styles.workspaceTabsRow}>
            <div className={styles.workspaceTabs}>
              {PROFILE_TABS.map((t) => (
                <span key={t.key} className={styles.workspaceTab}>
                  {t.label}
                </span>
              ))}
            </div>
          </div>
        </header>
        <div className={styles.workspaceBody}>
          <div className={styles.skeletonList} aria-busy="true">
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
            <div className={styles.skeletonRow} />
          </div>
        </div>
      </div>
    );
  }

  if (loadError || !profile || !profileForm) {
    return (
      <div className={`${styles.page} ${styles.workspacePage}`}>
        <header className={styles.workspaceHeader}>
          <div className={styles.workspaceTopRow}>
            <div className={styles.workspaceTitleBlock}>
              <Link to={backLinkTo} className={styles.profileBackBtn} aria-label={backLinkLabel}>
                <ArrowLeftIcon size={16} />
              </Link>
              <div className={styles.workspaceTitleCopy}>
                <h1 className={styles.workspaceTitle}>Профиль сотрудника</h1>
                <p className={styles.workspaceMeta}>{backLinkLabel}</p>
              </div>
            </div>
          </div>
        </header>
        <div className={styles.workspaceBody}>
          <div className={styles.emptyState}>
            <p className={styles.emptyText}>{loadError || 'Профиль сотрудника не найден.'}</p>
            <Link to={backLinkTo} className={styles.secondaryBtn}>
              Вернуться к списку
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const roleCompetencies = (competencyStats.comps || []).filter((c) => c.is_required !== null);
  const compChartItems = roleCompetencies.length > 0 ? roleCompetencies : competencyStats.comps;
  const compChartReached = compChartItems.filter((c) => c.status === 'reached').length;
  const compChartInProgress = compChartItems.filter((c) => c.status === 'in_progress').length;
  const compChartNotStarted = compChartItems.length - compChartReached - compChartInProgress;
  const compChartPct =
    compChartItems.length > 0 ? Math.round((compChartReached / compChartItems.length) * 100) : null;

  const formalChartSegments = [
    { key: 'matched', label: 'Выполнено', count: formalCheckStats.matched, color: 'var(--chart-done)' },
    { key: 'missing', label: 'Нет данных', count: formalCheckStats.missing, color: 'var(--chart-progress)' },
    { key: 'mismatch', label: 'Не подходит', count: formalCheckStats.mismatch, color: 'var(--chart-fail)' },
  ];

  const competencyChartSegments = [
    { key: 'reached', label: 'Выполнено', count: compChartReached, color: 'var(--chart-done)' },
    { key: 'in_progress', label: 'В процессе', count: compChartInProgress, color: 'var(--chart-progress)' },
    { key: 'not_started', label: 'Не выполнено', count: compChartNotStarted, color: 'var(--chart-fail)' },
  ];

  const tabCounts = {
    overview: null,
    competencies: profile.competencies?.length ?? 0,
    documents: profile.documents?.length ?? 0,
    moodle: profile.moodle_courses?.length ?? 0,
    roadmap: employeePlans.length,
  };

  return (
    <div className={`${styles.page} ${styles.workspacePage}`}>
      {/* Hidden input for quick attach on any document row */}
      <input
        ref={rowAttachInputRef}
        type="file"
        hidden
        onChange={handleDirectRowAttach}
      />

      {/* Flush 2A Two-Tier Header starting directly from the left sidebar */}
      <header className={styles.workspaceHeader}>
        <div className={styles.workspaceTopRow}>
          <div className={styles.workspaceTitleBlock}>
            <Link
              to={backLinkTo}
              className={styles.profileBackBtn}
              title={`Назад: ${backLinkLabel}`}
              aria-label={`Назад: ${backLinkLabel}`}
            >
              <ArrowLeftIcon size={16} />
            </Link>

            <span
              className={styles.profileHeaderAvatar}
              style={{ background: avatarColorFor(profile.id || profile.name) }}
              aria-hidden="true"
            >
              {employeeInitials(profile)}
            </span>

            <div className={styles.workspaceTitleCopy}>
              <h1 className={styles.workspaceTitle}>{profile.name}</h1>
            </div>
          </div>

          <div className={styles.workspaceActions}>

            {activeTab === 'overview' && canEdit && (
              <button
                type="submit"
                form="employee-profile-form"
                className={styles.primaryBtn}
                disabled={savingProfile}
              >
                {savingProfile ? 'Сохранение...' : 'Сохранить данные'}
              </button>
            )}

            {activeTab === 'documents' && canEdit && (
              <button
                type="button"
                className={styles.primaryBtn}
                onClick={() => openAddDocDrawer(null)}
              >
                <PlusIcon size={15} />
                <span>Добавить документ</span>
              </button>
            )}

            {activeTab === 'roadmap' && canEdit && (
              <button
                type="button"
                className={styles.primaryBtn}
                onClick={() => setRoadmapDrawerOpen(true)}
              >
                <RouteIcon size={15} />
                <span>Сформировать маршрут</span>
              </button>
            )}
          </div>
        </div>

        <div className={styles.workspaceTabsRow}>
          <nav className={styles.workspaceTabs} aria-label="Разделы профиля сотрудника">
            {PROFILE_TABS.map((item) => {
              const isActive = activeTab === item.key;
              const countVal = tabCounts[item.key];
              return (
                <button
                  key={item.key}
                  type="button"
                  className={`${styles.workspaceTab} ${styles.workspaceTabBtn} ${
                    isActive ? styles.workspaceTabActive : ''
                  }`}
                  onClick={() => setActiveTab(item.key)}
                  aria-current={isActive ? 'page' : undefined}
                >
                  <span>{item.label}</span>
                  {countVal !== null && (
                    <span className={styles.workspaceTabCount}>{countVal}</span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      <div className={styles.workspaceBody}>
        {/* ================= TAB 1: ГЛАВНАЯ ================= */}
        {activeTab === 'overview' && (
          <div className={styles.profileOverviewSplit}>
            {/* Left: Кадровые данные */}
            <section className={styles.profileFormPane} aria-label="Кадровые данные">
              <div className={styles.profilePaneBar}>
                <span>Кадровые данные</span>
                <span>{canEdit ? 'Редактирование доступно' : 'Только просмотр'}</span>
              </div>

              <form
                id="employee-profile-form"
                className={styles.profilePaneScroll}
                onSubmit={handleSaveProfile}
              >
                <div className={styles.formGrid}>
                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Подразделение</span>
                    <select
                      className={styles.select}
                      value={profileForm.department_id}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, department_id: e.target.value }))
                      }
                      disabled={!canEdit}
                    >
                      <option value="">Не указано</option>
                      {departments.map((dept) => (
                        <option key={dept.id} value={String(dept.id)}>
                          {dept.name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Штатная роль</span>
                    <select
                      className={styles.select}
                      value={profileForm.staffing_role_id}
                      onChange={(e) => handleRoleSelectChange(e.target.value)}
                      disabled={!canEdit}
                    >
                      <option value="">Не назначена</option>
                      {staffingRoles.map((r) => (
                        <option key={r.id} value={String(r.id)}>
                          {r.title}
                          {r.department_name ? ` (${r.department_name})` : ''}
                        </option>
                      ))}
                      {!canOpenDirectory && profile.staffing_role && (
                        <option value={String(profile.staffing_role.id)}>
                          {profile.staffing_role.title}
                        </option>
                      )}
                    </select>
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Должность</span>
                    <input
                      type="text"
                      className={styles.input}
                      value={profileForm.position}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, position: e.target.value }))
                      }
                      disabled={!canEdit}
                      placeholder="Название должности"
                    />
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Руководитель</span>
                    <select
                      className={styles.select}
                      value={profileForm.manager_id}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, manager_id: e.target.value }))
                      }
                      disabled={!canEdit}
                    >
                      <option value="">Не указан</option>
                      {managerOptions.map((m) => (
                        <option key={m.id} value={String(m.id)}>
                          {m.name}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Стаж (лет)</span>
                    <input
                      type="number"
                      min="0"
                      max="80"
                      step="0.5"
                      className={`${styles.input} ${styles.tabular}`}
                      value={profileForm.experience_years}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, experience_years: e.target.value }))
                      }
                      disabled={!canEdit}
                      placeholder="0"
                    />
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Пол</span>
                    <select
                      className={styles.select}
                      value={profileForm.gender}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, gender: e.target.value }))
                      }
                      disabled={!canEdit}
                    >
                      <option value="">Не указан</option>
                      <option value="male">Мужской</option>
                      <option value="female">Женский</option>
                    </select>
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>
                      <span>Дата рождения</span>
                      {liveAge !== null && (
                        <span className={styles.fieldHint}>
                          {liveAge} {pluralizeRu(liveAge, 'год', 'года', 'лет')}
                        </span>
                      )}
                    </span>
                    <input
                      type="date"
                      className={`${styles.input} ${styles.tabular}`}
                      value={profileForm.birth_date}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, birth_date: e.target.value }))
                      }
                      disabled={!canEdit}
                    />
                  </label>

                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Дата приёма</span>
                    <input
                      type="date"
                      className={`${styles.input} ${styles.tabular}`}
                      value={profileForm.employment_started_at}
                      onChange={(e) =>
                        setProfileForm((prev) => ({
                          ...prev,
                          employment_started_at: e.target.value,
                        }))
                      }
                      disabled={!canEdit}
                    />
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Образование</span>
                    <input
                      type="text"
                      className={styles.input}
                      value={profileForm.education_level}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, education_level: e.target.value }))
                      }
                      disabled={!canEdit}
                      placeholder="Например, Высшее техническое или СПО"
                    />
                  </label>

                  <label className={`${styles.field} ${styles.fieldFull}`}>
                    <span className={styles.fieldLabel}>Заметка HR</span>
                    <textarea
                      className={styles.textarea}
                      value={profileForm.hr_notes}
                      onChange={(e) =>
                        setProfileForm((prev) => ({ ...prev, hr_notes: e.target.value }))
                      }
                      disabled={!canEdit}
                      placeholder="Кадровые пометки"
                    />
                  </label>
                </div>
              </form>
            </section>

            {/* Right: Соответствие требованиям роли (формальные требования + компетенции) */}
            <aside className={styles.profileBatteryPane} aria-label="Соответствие требованиям роли">
              <div className={styles.profilePaneBar}>
                <span>Соответствие требованиям роли</span>
                <span>{profile.staffing_role?.title || 'Роль не назначена'}</span>
              </div>

              <div className={styles.profileRightScroll}>
                <div className={styles.readinessBlockSection}>
                  <ProfileReadinessChart
                    title="Формальные требования"
                    percent={formalCheckStats.pct}
                    segments={formalChartSegments}
                  />

                  {formalCheckStats.total === 0 ? (
                    <p className={styles.readinessBlockEmpty}>
                      {profile.staffing_role_id
                        ? 'Для назначенной должности не указаны формальные требования.'
                        : 'Назначьте штатную роль слева, чтобы рассчитать соответствие.'}
                    </p>
                  ) : (
                    <div className={styles.readinessItemsList}>
                      {formalCheckStats.checks.map((item) => {
                        const statusLabel = FORMAL_CHECK_STATUS_LABELS[item.status] || item.status;
                        const glyphState =
                          item.status === 'matched'
                            ? 'done'
                            : item.status === 'mismatch'
                              ? 'fail'
                              : 'progress';
                        return (
                          <div key={item.key} className={styles.readinessItemRow}>
                            <ReadinessItemIcon state={glyphState} label={statusLabel} />
                            <div className={styles.checkInlineText}>
                              <strong className={styles.checkInlineLabel}>{item.label}:</strong>{' '}
                              <span>{item.actual}</span>
                              <span className={styles.checkInlineReq}>, требуется: {item.required}</span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>

                <div className={styles.readinessBlockSection}>
                  <ProfileReadinessChart
                    title="Соответствие компетенциям"
                    percent={compChartPct}
                    segments={competencyChartSegments}
                    action={
                      compChartItems.length > 0 ? (
                        <button
                          type="button"
                          className={styles.readinessChartLink}
                          onClick={() => setActiveTab('competencies')}
                        >
                          Подробнее
                        </button>
                      ) : null
                    }
                  />

                  {compChartItems.length === 0 ? (
                    <p className={styles.readinessBlockEmpty}>
                      {profile.staffing_role_id
                        ? 'К назначенной должности пока не привязаны компетенции.'
                        : 'Назначьте штатную роль, чтобы увидеть список компетенций.'}
                    </p>
                  ) : (
                    <div className={styles.readinessItemsList}>
                      {compChartItems.map((comp) => {
                        const statusLabel = COMPETENCY_STATUS_LABELS[comp.status] || comp.status;
                        const glyphState =
                          comp.status === 'reached'
                            ? 'done'
                            : comp.status === 'in_progress'
                              ? 'progress'
                              : 'fail';
                        const compTitle = formatCompetencyTitle(comp.name, comp.grade_label);
                        return (
                          <button
                            key={comp.competency_id}
                            type="button"
                            className={`${styles.readinessItemRow} ${styles.readinessItemBtn}`}
                            onClick={() => {
                              setExpandedComps((prev) => ({ ...prev, [comp.competency_id]: true }));
                              setActiveTab('competencies');
                            }}
                          >
                            <ReadinessItemIcon state={glyphState} label={statusLabel} />
                            <span className={styles.readinessCompName}>
                              {compTitle}
                              {comp.is_required === true && (
                                <span
                                  className={styles.requiredStar}
                                  aria-label="Обязательная компетенция"
                                >
                                  *
                                </span>
                              )}
                            </span>
                            {comp.status === 'in_progress' && comp.progress_percent > 0 && (
                              <span className={`${styles.readinessCompPct} ${styles.tabular}`}>
                                {Math.round(comp.progress_percent)}%
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              </div>
            </aside>
          </div>
        )}

        {/* ================= TAB 2: КОМПЕТЕНЦИИ ================= */}
        {activeTab === 'competencies' && (
          <section className={styles.profileTabPane} aria-label="Компетенции сотрудника">
            <div className={styles.profileSummaryBar}>
              <div
                className={styles.compThinBarWrap}
                role="img"
                aria-label={`Компетенции: подтверждено ${competencyStats.reached}, в процессе ${competencyStats.inProgress}, пробелов ${competencyStats.missing} из ${competencyStats.comps.length}`}
              >
                <div className={styles.compThinBar}>
                  {competencyStats.comps.length > 0 && (
                    <>
                      {competencyStats.reached > 0 && (
                        <span
                          className={`${styles.compThinBarSeg} ${styles.compThinBarReached}`}
                          style={{
                            width: `${(competencyStats.reached / competencyStats.comps.length) * 100}%`,
                          }}
                          title={`Подтверждено: ${competencyStats.reached}`}
                        />
                      )}
                      {competencyStats.inProgress > 0 && (
                        <span
                          className={`${styles.compThinBarSeg} ${styles.compThinBarProgress}`}
                          style={{
                            width: `${(competencyStats.inProgress / competencyStats.comps.length) * 100}%`,
                          }}
                          title={`В процессе: ${competencyStats.inProgress}`}
                        />
                      )}
                      {competencyStats.missing > 0 && (
                        <span
                          className={`${styles.compThinBarSeg} ${styles.compThinBarMissing}`}
                          style={{
                            width: `${(competencyStats.missing / competencyStats.comps.length) * 100}%`,
                          }}
                          title={`Пробелов: ${competencyStats.missing}`}
                        />
                      )}
                    </>
                  )}
                </div>
              </div>

              {competencyStats.comps.length > 0 && (
                <button
                  type="button"
                  className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                  onClick={toggleAllComps}
                >
                  {competencyStats.allOpen ? 'Свернуть все' : 'Развернуть все'}
                </button>
              )}
            </div>

            <div className={styles.profileTabScroll}>
              {!profile.staffing_role_id && competencyStats.comps.length === 0 ? (
                <div className={styles.emptyState}>
                  <p className={styles.emptyText}>
                    Штатная роль не назначена. Выберите должность на вкладке «Главная».
                  </p>
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    onClick={() => setActiveTab('overview')}
                  >
                    Перейти на «Главную»
                  </button>
                </div>
              ) : competencyStats.comps.length === 0 ? (
                <div className={styles.emptyState}>
                  <p className={styles.emptyText}>
                    К назначенной должности пока не привязаны карточки компетенций.
                  </p>
                </div>
              ) : (
                competencyStats.comps.map((comp) => {
                  const isOpen = Boolean(expandedComps[comp.competency_id]);
                  const roleTag =
                    comp.is_required === true
                      ? 'Обязательная'
                      : comp.is_required === false
                        ? 'Желательная'
                        : 'Дополнительная';
                  const progressText =
                    comp.rule_mode === 'all_required'
                      ? `Условия: ${comp.mandatory_done}/${comp.mandatory_total}`
                      : `Обяз. ${comp.mandatory_done}/${comp.mandatory_total} · Баллы ${comp.optional_points_earned}/${comp.min_optional_points || comp.optional_points_max}`;

                  return (
                    <div key={comp.competency_id} className={styles.compSection}>
                      <button
                        type="button"
                        className={`${styles.compHeader} ${styles.profileCompHeader}`}
                        onClick={() => toggleComp(comp.competency_id)}
                        aria-expanded={isOpen}
                      >
                        <span className={styles.compHeaderLeft}>
                          <span className={`${styles.compChevron} ${isOpen ? styles.compChevronOpen : ''}`}>
                            <ChevronIcon size={16} />
                          </span>
                          <span className={styles.compName}>
                            {formatCompetencyTitle(comp.name, comp.grade_label)}
                          </span>
                          <span className={styles.tag}>{roleTag}</span>
                        </span>
                        <span className={styles.compHeaderRight}>
                          <span>{progressText}</span>
                          {comp.strength_bonus_points > 0 && (
                            <span className={`${styles.badge} ${styles.badgeGreen}`}>
                              +{comp.strength_bonus_points} б.
                            </span>
                          )}
                        </span>
                      </button>

                      {isOpen && (
                        <div className={styles.compBody}>
                          <div className={styles.tableScroll}>
                            <table
                              className={`${styles.dataTable} ${styles.profileFullTable} ${styles.compCriteriaTable}`}
                            >
                              <thead>
                                <tr>
                                  <th><span className={styles.colHeaderPill}>Условие</span></th>
                                  <th><span className={styles.colHeaderPill}>Правило</span></th>
                                  <th><span className={styles.colHeaderPill}>Факт / источник</span></th>
                                  {canEdit && <th><span className={styles.colHeaderPill}>Управление</span></th>}
                                </tr>
                              </thead>
                              <tbody>
                                {(comp.criteria || []).map((crit) => {
                                  const TypeIcon = CRITERION_ICONS[crit.criterion_type] || ChecklistIcon;
                                  const isBusy = updatingCriterionId === crit.id;
                                  const isMoodleAutoDone =
                                    crit.criterion_type === 'moodle_course' &&
                                    crit.effective_source === 'moodle' &&
                                    crit.status === 'completed';

                                  const subtitleParts = [];
                                  if (
                                    crit.criterion_type === 'moodle_course' &&
                                    crit.moodle_course_name &&
                                    crit.moodle_course_name !== crit.title
                                  ) {
                                    subtitleParts.push(crit.moodle_course_name);
                                  }
                                  if (crit.required_months) {
                                    subtitleParts.push(`от ${crit.required_months} мес.`);
                                  }
                                  if (crit.document_type_label) {
                                    subtitleParts.push(crit.document_type_label);
                                  }

                                  return (
                                    <tr key={crit.id}>
                                      <td>
                                        <div className={styles.criterionTypeInline}>
                                          <TypeIcon size={15} />
                                          <div>
                                            <span className={styles.cellPrimary}>{crit.title}</span>
                                            {subtitleParts.length > 0 && (
                                              <span className={styles.cellSecondary}>
                                                {subtitleParts.join(' · ')}
                                              </span>
                                            )}
                                          </div>
                                        </div>
                                      </td>
                                      <td className={styles.tabular}>
                                        {comp.rule_mode === 'all_required' || crit.is_mandatory
                                          ? 'Обязательно'
                                          : `+${crit.points} б.`}
                                      </td>
                                      <td>
                                        {crit.effective_source === 'moodle' ? (
                                          <span
                                            className={`${styles.badge} ${
                                              crit.status === 'completed' ? styles.badgeGreen : styles.badgeAmber
                                            }`}
                                          >
                                            Moodle · {Math.round(crit.moodle_progress ?? (crit.status === 'completed' ? 100 : 0))}%
                                          </span>
                                        ) : crit.document_issue ? (
                                          <span className={`${styles.badge} ${styles.badgeAmber}`}>
                                            {crit.document_issue}
                                          </span>
                                        ) : crit.effective_source === 'document' && crit.status === 'completed' ? (
                                          <span className={`${styles.badge} ${styles.badgeGreen}`}>
                                            Документ · проверен
                                          </span>
                                        ) : crit.status === 'completed' ? (
                                          <span className={`${styles.badge} ${styles.badgeGreen}`}>
                                            Подтверждено HR
                                          </span>
                                        ) : crit.status === 'in_progress' ? (
                                          <span className={`${styles.badge} ${styles.badgeAmber}`}>
                                            В процессе
                                          </span>
                                        ) : (
                                          <span>—</span>
                                        )}
                                      </td>
                                      {canEdit && (
                                        <td>
                                          <div className={styles.criterionControlStack}>
                                            <select
                                              className={`${styles.select} ${styles.selectCompact}`}
                                              value={isMoodleAutoDone ? 'completed' : crit.manual_status}
                                              disabled={isBusy || isMoodleAutoDone}
                                              onChange={(e) =>
                                                handleCriterionUpdate(
                                                  crit,
                                                  e.target.value,
                                                  crit.document_id,
                                                )
                                              }
                                              aria-label={`Статус условия ${crit.title}`}
                                            >
                                              <option value="not_started">
                                                {CRITERION_STATUS_LABELS.not_started}
                                              </option>
                                              <option value="in_progress">
                                                {CRITERION_STATUS_LABELS.in_progress}
                                              </option>
                                              <option value="completed">
                                                {CRITERION_STATUS_LABELS.completed}
                                              </option>
                                            </select>

                                            {crit.criterion_type === 'document' && (
                                              <select
                                                className={`${styles.select} ${styles.selectCompact}`}
                                                value={crit.document_id ?? ''}
                                                disabled={isBusy}
                                                onChange={(e) => {
                                                  const nextDocId =
                                                    e.target.value === '' ? null : Number(e.target.value);
                                                  const nextStatus =
                                                    nextDocId && crit.manual_status === 'not_started'
                                                      ? 'completed'
                                                      : crit.manual_status;
                                                  handleCriterionUpdate(crit, nextStatus, nextDocId);
                                                }}
                                                aria-label={`Документ для условия ${crit.title}`}
                                              >
                                                <option value="">Без документа</option>
                                                {(profile.documents || []).map((doc) => (
                                                  <option key={doc.id} value={String(doc.id)}>
                                                    {doc.title} ({DOC_STATUS_LABELS[doc.effective_status] || doc.effective_status})
                                                  </option>
                                                ))}
                                              </select>
                                            )}
                                          </div>
                                        </td>
                                      )}
                                    </tr>
                                  );
                                })}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </section>
        )}

        {/* ================= TAB 3: ДОКУМЕНТЫ ================= */}
        {activeTab === 'documents' && (
          <section className={styles.profileTabPane} aria-label="Документы сотрудника">
            <div className={styles.profileTabScroll}>
              {!profile.documents || profile.documents.length === 0 ? (
                <div className={styles.emptyState}>
                  <p className={styles.emptyText}>Документы пока не добавлены.</p>
                </div>
              ) : (
                <div className={styles.tableScroll}>
                  <table className={`${styles.dataTable} ${styles.profileFullTable}`}>
                    <thead>
                      <tr>
                        <th><span className={styles.colHeaderPill}>Документ и файл</span></th>
                        <th><span className={styles.colHeaderPill}>Тип и номер</span></th>
                        <th><span className={styles.colHeaderPill}>Срок действия</span></th>
                        <th><span className={styles.colHeaderPill}>Статус</span></th>
                        <th className={styles.alignRight}><span className={styles.colHeaderPill}>Действия</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {profile.documents.map((doc) => {
                        const isUploading = uploadingDocId === doc.id;
                        const isDownloading = downloadingDocId === doc.id;

                        return (
                          <tr key={doc.id}>
                            <td>
                              <span className={styles.cellPrimary}>{doc.title}</span>
                              {doc.notes && <span className={styles.cellSecondary}>{doc.notes}</span>}
                              {doc.has_file ? (
                                <button
                                  type="button"
                                  className={styles.docFilePill}
                                  onClick={() => handleDownloadFile(doc)}
                                  disabled={isDownloading}
                                  title="Скачать прикреплённый файл"
                                >
                                  <PaperclipIcon size={12} />
                                  <span className={styles.docFilePillName}>
                                    {isDownloading ? 'Скачивание…' : doc.file_name}
                                  </span>
                                  {doc.file_size ? (
                                    <span className={styles.docFilePillSize}>
                                      {formatFileSize(doc.file_size)}
                                    </span>
                                  ) : null}
                                </button>
                              ) : canEdit ? (
                                <button
                                  type="button"
                                  className={styles.docAttachBtn}
                                  disabled={isUploading}
                                  onClick={() => {
                                    rowAttachDocIdRef.current = doc.id;
                                    rowAttachInputRef.current?.click();
                                  }}
                                >
                                  <UploadIcon size={12} />
                                  <span>{isUploading ? 'Загрузка…' : 'Прикрепить файл'}</span>
                                </button>
                              ) : null}
                            </td>
                            <td>
                              <span className={styles.cellPrimary}>
                                {DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type}
                              </span>
                              <span className={`${styles.cellSecondary} ${styles.tabular}`}>
                                {doc.doc_number ? `№ ${doc.doc_number}` : 'Без номера'}
                              </span>
                            </td>
                            <td className={styles.tabular}>
                              <span className={styles.cellPrimary}>
                                {doc.expires_at ? `до ${formatDateRu(doc.expires_at)}` : 'Бессрочный'}
                              </span>
                              {doc.issued_at && (
                                <span className={styles.cellSecondary}>
                                  выдан {formatDateRu(doc.issued_at)}
                                </span>
                              )}
                            </td>
                            <td>
                              <DocStatusGlyph status={doc.effective_status} />
                            </td>
                            <td>
                              <div className={styles.actionsCell}>
                                {doc.has_file && (
                                  <button
                                    type="button"
                                    className={styles.iconBtn}
                                    onClick={() => handleDownloadFile(doc)}
                                    disabled={isDownloading}
                                    aria-label={`Скачать файл ${doc.file_name}`}
                                    title="Скачать файл"
                                  >
                                    <DownloadIcon size={14} />
                                  </button>
                                )}
                                {canEdit && doc.verification_status !== 'verified' && (
                                  <button
                                    type="button"
                                    className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                                    onClick={() => handleQuickVerifyDoc(doc)}
                                  >
                                    <CheckIcon size={13} />
                                    <span>Подтвердить</span>
                                  </button>
                                )}
                                {canEdit && (
                                  <>
                                    <button
                                      type="button"
                                      className={styles.iconBtn}
                                      onClick={() => openEditDocDrawer(doc)}
                                      aria-label={`Изменить документ ${doc.title}`}
                                      title="Изменить"
                                    >
                                      <EditIcon size={14} />
                                    </button>
                                    <button
                                      type="button"
                                      className={styles.dangerIconBtn}
                                      onClick={() => setDeleteDocTarget(doc)}
                                      aria-label={`Удалить документ ${doc.title}`}
                                      title="Удалить"
                                    >
                                      <TrashIcon size={14} />
                                    </button>
                                  </>
                                )}
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {canEdit && (
                <div className={styles.docUploadCardWrap}>
                  <div
                    className={`${styles.docUploadCard} ${
                      stripDragging ? styles.docUploadCardDragging : ''
                    }`}
                    onDragOver={(e) => {
                      e.preventDefault();
                      setStripDragging(true);
                    }}
                    onDragLeave={() => setStripDragging(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setStripDragging(false);
                      const dropped = e.dataTransfer?.files?.[0];
                      if (dropped) openAddDocDrawer(dropped);
                    }}
                  >
                    <div className={styles.docUploadHint}>
                      <UploadIcon size={18} />
                      <div className={styles.docUploadTextStack}>
                        <span className={styles.docUploadTitle}>
                          Перетащите файл документа сюда или выберите с компьютера
                        </span>
                        <span className={styles.docUploadSub}>
                          PDF, изображения, DOCX, XLSX · до 15 МБ
                        </span>
                      </div>
                    </div>

                    <div>
                      <input
                        ref={quickUploadInputRef}
                        type="file"
                        hidden
                        onChange={(e) => {
                          const picked = e.target.files?.[0];
                          e.target.value = '';
                          if (picked) openAddDocDrawer(picked);
                        }}
                      />
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                        onClick={() => quickUploadInputRef.current?.click()}
                      >
                        <UploadIcon size={14} />
                        <span>Загрузить файл</span>
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </section>
        )}

        {/* ================= TAB 4: КУРСЫ MOODLE ================= */}
        {activeTab === 'moodle' && (
          <section className={styles.profileTabPane} aria-label="Курсы Moodle сотрудника">
            <div className={styles.profileSummaryBar}>
              <div className={styles.profileSummaryStats}>
                <span>
                  Всего курсов: <strong>{moodleStats.courses.length}</strong>
                </span>
                <span>
                  Завершено: <strong style={{ color: 'var(--green)' }}>{moodleStats.completed}</strong>
                </span>
                <span>
                  В процессе: <strong style={{ color: 'var(--amber)' }}>{moodleStats.inProgress}</strong>
                </span>
                {moodleStats.avgProgress !== null && (
                  <span>
                    Средний прогресс: <strong>{moodleStats.avgProgress}%</strong>
                  </span>
                )}
              </div>
            </div>

            <div className={styles.profileTabScroll}>
              {moodleStats.courses.length === 0 ? (
                <div className={styles.emptyState}>
                  <p className={styles.emptyText}>Назначенных курсов Moodle нет.</p>
                </div>
              ) : (
                <div className={styles.tableScroll}>
                  <table className={`${styles.dataTable} ${styles.profileFullTable}`}>
                    <thead>
                      <tr>
                        <th><span className={styles.colHeaderPill}>Курс</span></th>
                        <th><span className={styles.colHeaderPill}>Статус</span></th>
                        <th><span className={styles.colHeaderPill}>Прогресс</span></th>
                        <th><span className={styles.colHeaderPill}>Завершён</span></th>
                        <th className={styles.alignRight}><span className={styles.colHeaderPill}>Оценка</span></th>
                      </tr>
                    </thead>
                    <tbody>
                      {moodleStats.courses.map((course) => {
                        const isDone =
                          course.status === 'completed' ||
                          course.completed_at !== null ||
                          (course.progress ?? 0) >= 100;
                        const pct =
                          course.progress !== null && course.progress !== undefined
                            ? Math.min(100, Math.max(0, Math.round(course.progress)))
                            : null;
                        return (
                          <tr key={course.course_id}>
                            <td>
                              <span className={styles.cellPrimary}>{course.course_name}</span>
                              {course.shortname && (
                                <span className={styles.cellSecondary}>{course.shortname}</span>
                              )}
                            </td>
                            <td>
                              <span
                                className={`${styles.moodleStatusText} ${
                                  isDone ? styles.moodleStatusDone : styles.moodleStatusProgress
                                }`}
                              >
                                {MOODLE_STATUS_LABELS[course.status] || course.status || 'Назначен'}
                              </span>
                            </td>
                            <td>
                              {pct !== null ? (
                                <div className={styles.moodleProgressCell}>
                                  <div className={styles.progressTrack} style={{ width: '96px', marginTop: 0 }}>
                                    <div
                                      className={`${styles.progressFill} ${isDone ? styles.progressFillDone : ''}`}
                                      style={{ width: `${pct}%` }}
                                    />
                                  </div>
                                  <span className={styles.tabular}>{pct}%</span>
                                </div>
                              ) : (
                                <span>—</span>
                              )}
                            </td>
                            <td className={styles.tabular}>{formatDateRu(course.completed_at)}</td>
                            <td className={`${styles.alignRight} ${styles.tabular}`}>
                              {course.grade !== null && course.grade !== undefined ? course.grade : '—'}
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

        {/* ================= TAB 5: КАРТА РАЗВИТИЯ ================= */}
        {activeTab === 'roadmap' && (
          <section className={styles.profileTabPane} aria-label="Карта развития сотрудника">
            <div className={styles.profileTabScroll}>
              {activeRoadmapDetail ? (
                <>
                  <div className={styles.roadmapSummaryStrip}>
                    <div className={styles.roadmapSummaryMain}>
                      <strong>{activeRoadmapDetail.title}</strong>
                      <span className={styles.tabular}>
                        Выполнено {activeRoadmapDetail.completed_items} из {activeRoadmapDetail.total_items} ({activeRoadmapDetail.progress_percent}%)
                      </span>
                      <span className={styles.tabular}>
                        Срок: {formatDateRangeRu(activeRoadmapDetail.start_date, activeRoadmapDetail.target_date)}
                      </span>
                    </div>
                    <Link
                      to={`/hr/roadmaps/${activeRoadmapDetail.id}`}
                      className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                    >
                      Открыть полностью
                    </Link>
                  </div>
                  <RoadmapTimeline plan={activeRoadmapDetail} mode="employee" />
                </>
              ) : (
                <div className={styles.emptyState}>
                  <p className={styles.emptyText}>
                    Активной карты развития у сотрудника сейчас нет.
                  </p>
                  {canEdit && (
                    <button
                      type="button"
                      className={styles.primaryBtn}
                      onClick={() => setRoadmapDrawerOpen(true)}
                    >
                      <RouteIcon size={15} />
                      <span>Сформировать маршрут</span>
                    </button>
                  )}
                </div>
              )}

              {employeePlans.filter((p) => p.id !== activeRoadmapDetail?.id).length > 0 && (
                <div className={styles.roadmapHistorySection}>
                  <div className={styles.roadmapPhaseBar}>
                    <h2 className={styles.roadmapPhaseTitle}>Черновики и история маршрутов</h2>
                  </div>
                  <div className={styles.roadmapHistoryList}>
                    {employeePlans
                      .filter((p) => p.id !== activeRoadmapDetail?.id)
                      .map((p) => (
                        <Link
                          key={p.id}
                          to={`/hr/roadmaps/${p.id}`}
                          className={styles.roadmapHistoryLinkRow}
                        >
                          <div className={styles.roadmapHistoryTitleWrap}>
                            <strong>{p.title}</strong>
                            <span className={styles.tabular}>
                              {p.target_role_title} · {formatDateRangeRu(p.start_date, p.target_date)} ·{' '}
                              {p.completed_items}/{p.total_items} шагов
                            </span>
                          </div>
                          <span
                            className={`${styles.badge} ${
                              p.status === 'completed'
                                ? styles.badgeGreen
                                : p.status === 'active'
                                  ? styles.badgeAmber
                                  : styles.badgeNeutral
                            }`}
                          >
                            {ROADMAP_STATUS_LABELS[p.status] || p.status}
                          </span>
                        </Link>
                      ))}
                  </div>
                </div>
              )}
            </div>
          </section>
        )}
      </div>

      <CreateRoadmapDrawer
        open={roadmapDrawerOpen}
        onClose={() => setRoadmapDrawerOpen(false)}
        employees={[{ id: profile.id, name: profile.name, department: profile.department }]}
        staffingRoles={staffingRoles}
        defaultUserId={profile.id}
        defaultRoleId={profile.staffing_role_id}
        lockEmployee
        onCreated={fetchRoadmapsForEmployee}
      />

      {/* Add / Edit Document Drawer with File Upload */}
      {docDrawerOpen && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !savingDoc) setDocDrawerOpen(false);
          }}
        >
          <div
            className={`${styles.drawer} ${styles.drawerNarrow}`}
            role="dialog"
            aria-modal="true"
            aria-labelledby="doc-drawer-title"
          >
            <header className={styles.drawerHeader}>
              <h2 id="doc-drawer-title">
                {editingDoc ? 'Редактирование документа' : 'Новый документ'}
              </h2>
              <button
                type="button"
                className={styles.iconBtn}
                onClick={() => !savingDoc && setDocDrawerOpen(false)}
                aria-label="Закрыть"
              >
                <CloseIcon size={16} />
              </button>
            </header>

            <form id="employee-doc-form" className={styles.drawerBody} onSubmit={handleSaveDoc} noValidate>
              <div className={styles.formGrid}>
                <div className={`${styles.field} ${styles.fieldFull}`}>
                  <span className={styles.fieldLabel}>Файл документа</span>
                  <input
                    ref={drawerFileInputRef}
                    type="file"
                    hidden
                    onChange={(e) => {
                      const picked = e.target.files?.[0];
                      e.target.value = '';
                      if (picked) handlePickFileForDrawer(picked);
                    }}
                  />

                  {pendingFile ? (
                    <div className={styles.docSelectedFileBar}>
                      <div className={styles.docSelectedFileInfo}>
                        <PaperclipIcon size={14} />
                        <span>{pendingFile.name}</span>
                        <small className={styles.fieldHint}>{formatFileSize(pendingFile.size)}</small>
                      </div>
                      <button
                        type="button"
                        className={styles.ghostBtn}
                        onClick={() => setPendingFile(null)}
                      >
                        Убрать
                      </button>
                    </div>
                  ) : editingDoc?.has_file && !removeExistingFile ? (
                    <div className={styles.docSelectedFileBar}>
                      <div className={styles.docSelectedFileInfo}>
                        <PaperclipIcon size={14} />
                        <span>{editingDoc.file_name}</span>
                        {editingDoc.file_size ? (
                          <small className={styles.fieldHint}>{formatFileSize(editingDoc.file_size)}</small>
                        ) : null}
                      </div>
                      <div className={styles.inlineRow}>
                        <button
                          type="button"
                          className={styles.ghostBtn}
                          onClick={() => drawerFileInputRef.current?.click()}
                        >
                          Заменить
                        </button>
                        <button
                          type="button"
                          className={styles.ghostBtn}
                          onClick={() => setRemoveExistingFile(true)}
                        >
                          Удалить
                        </button>
                      </div>
                    </div>
                  ) : (
                    <div
                      className={`${styles.docDropzoneBox} ${
                        drawerDragging ? styles.docDropzoneBoxDragging : ''
                      }`}
                      role="button"
                      tabIndex={0}
                      onClick={() => drawerFileInputRef.current?.click()}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          drawerFileInputRef.current?.click();
                        }
                      }}
                      onDragOver={(e) => {
                        e.preventDefault();
                        setDrawerDragging(true);
                      }}
                      onDragLeave={() => setDrawerDragging(false)}
                      onDrop={(e) => {
                        e.preventDefault();
                        setDrawerDragging(false);
                        const dropped = e.dataTransfer?.files?.[0];
                        if (dropped) handlePickFileForDrawer(dropped);
                      }}
                    >
                      <UploadIcon size={18} />
                      <strong>Нажмите или перетащите файл</strong>
                      <span>PDF, PNG, JPG, DOCX, XLSX · до 15 МБ</span>
                    </div>
                  )}
                </div>

                <label className={`${styles.field} ${styles.fieldFull}`}>
                  <span className={styles.fieldLabel}>Название документа *</span>
                  <input
                    type="text"
                    className={`${styles.input} ${docErrors.title ? styles.inputError : ''}`}
                    value={docForm.title}
                    onChange={(e) => {
                      setDocForm((prev) => ({ ...prev, title: e.target.value }));
                      setDocErrors((prev) => ({ ...prev, title: undefined }));
                    }}
                    placeholder="Например, Диплом сварщика НАКС"
                  />
                  {docErrors.title && <p className={styles.fieldError}>{docErrors.title}</p>}
                </label>

                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Тип документа</span>
                  <select
                    className={styles.select}
                    value={docForm.doc_type}
                    onChange={(e) => setDocForm((prev) => ({ ...prev, doc_type: e.target.value }))}
                  >
                    {Object.entries(DOC_TYPE_LABELS).map(([key, label]) => (
                      <option key={key} value={key}>
                        {label}
                      </option>
                    ))}
                  </select>
                </label>

                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Номер</span>
                  <input
                    type="text"
                    className={styles.input}
                    value={docForm.doc_number}
                    onChange={(e) => setDocForm((prev) => ({ ...prev, doc_number: e.target.value }))}
                    placeholder="Серия / номер"
                  />
                </label>

                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Дата выдачи</span>
                  <input
                    type="date"
                    className={`${styles.input} ${styles.tabular}`}
                    value={docForm.issued_at}
                    onChange={(e) => setDocForm((prev) => ({ ...prev, issued_at: e.target.value }))}
                  />
                </label>

                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Действует до</span>
                  <input
                    type="date"
                    className={`${styles.input} ${styles.tabular} ${docErrors.expires_at ? styles.inputError : ''}`}
                    value={docForm.expires_at}
                    onChange={(e) => {
                      setDocForm((prev) => ({ ...prev, expires_at: e.target.value }));
                      setDocErrors((prev) => ({ ...prev, expires_at: undefined }));
                    }}
                  />
                  {docErrors.expires_at && <p className={styles.fieldError}>{docErrors.expires_at}</p>}
                </label>

                <label className={`${styles.field} ${styles.fieldFull}`}>
                  <span className={styles.fieldLabel}>Статус проверки</span>
                  <select
                    className={styles.select}
                    value={docForm.verification_status}
                    onChange={(e) =>
                      setDocForm((prev) => ({ ...prev, verification_status: e.target.value }))
                    }
                  >
                    <option value="pending">На проверке</option>
                    <option value="verified">Проверен</option>
                    <option value="rejected">Отклонён</option>
                  </select>
                </label>

                <label className={`${styles.field} ${styles.fieldFull}`}>
                  <span className={styles.fieldLabel}>Комментарий</span>
                  <textarea
                    className={styles.textarea}
                    value={docForm.notes}
                    onChange={(e) => setDocForm((prev) => ({ ...prev, notes: e.target.value }))}
                    placeholder="Кем выдан, особые отметки"
                  />
                </label>
              </div>
            </form>

            <footer className={styles.drawerFooter}>
              <button
                type="button"
                className={styles.secondaryBtn}
                onClick={() => setDocDrawerOpen(false)}
                disabled={savingDoc}
              >
                Отмена
              </button>
              <button
                type="submit"
                form="employee-doc-form"
                className={styles.primaryBtn}
                disabled={savingDoc}
              >
                {savingDoc ? 'Сохранение...' : 'Сохранить'}
              </button>
            </footer>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={Boolean(deleteDocTarget)}
        title="Удалить документ?"
        message={
          deleteDocTarget
            ? `Документ «${deleteDocTarget.title}» будет удалён из профиля. Связанные условия компетенций будут пересчитаны.`
            : ''
        }
        confirmLabel="Удалить"
        cancelLabel="Отмена"
        danger
        onConfirm={handleConfirmDeleteDoc}
        onCancel={() => setDeleteDocTarget(null)}
      />
    </div>
  );
}
