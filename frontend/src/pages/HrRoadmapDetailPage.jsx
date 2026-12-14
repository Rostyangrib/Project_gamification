import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import toast from 'react-hot-toast';
import { useApi } from '../api/client.js';
import { useAuth } from '../context/AuthContext.jsx';
import { canEditHrCatalog } from '../utils/roles.js';
import {
  ArrowLeftIcon,
  ChevronIcon,
  CloseIcon,
  PlayIcon,
  PlusIcon,
  RefreshIcon,
  TrashIcon,
} from '../components/DashboardIcons.jsx';
import ConfirmDialog from '../mcp/components/ConfirmDialog.tsx';
import TaskComplexity from '../components/TaskComplexity.jsx';
import RoadmapTimeline from '../components/hr/RoadmapTimeline.jsx';
import { formatDateRu, pluralizeRu } from '../utils/hrCompetencies.js';
import {
  ROADMAP_ITEM_STATUS_LABELS,
  ROADMAP_ITEM_TYPE_LABELS,
  ROADMAP_STATUS_LABELS,
  getTodayIsoDate,
} from '../utils/hrRoadmaps.js';
import styles from '../styles/HrWorkspace.module.css';

function getPlanStatusBadgeClass(status) {
  if (status === 'active') return styles.badgeOrange;
  if (status === 'completed') return styles.badgeGreen;
  return styles.badgeNeutral;
}

const EMPTY_ADD_FORM = {
  item_type: 'project_task',
  title: '',
  description: '',
  planned_start_at: getTodayIsoDate(),
  due_date: getTodayIsoDate(),
  mentor_id: '',
  is_mandatory: true,
  notes: '',
  assessment: null,
  assessing: false,
  points: '',
  adjustmentReason: '',
};

function buildRoadmapTaskDescription(planTitle, competencyName, description) {
  const parts = [];
  if (description && String(description).trim()) parts.push(String(description).trim());
  if (planTitle && String(planTitle).trim()) parts.push(`Карта развития: ${String(planTitle).trim()}`);
  if (competencyName && String(competencyName).trim()) parts.push(`Компетенция: ${String(competencyName).trim()}`);
  return parts.join('\n');
}

function buildOptionalAssessmentPayload({ title, description, assessment, points, adjustmentReason }) {
  if (!assessment) return undefined;
  const numPoints = Number(points);
  if (!Number.isInteger(numPoints) || numPoints < 1 || numPoints > 100) {
    throw new Error('Укажите целое число баллов от 1 до 100');
  }
  const reason = (adjustmentReason || '').trim();
  if (numPoints !== assessment.analysis.estimated_points && !reason) {
    throw new Error('Укажите причину корректировки баллов');
  }
  return {
    title: String(title || '').trim(),
    description: String(description || '').trim(),
    token: assessment.token,
    points: numPoints,
    reason,
  };
}

function RoadmapTaskAssessmentBox({
  title,
  description,
  assessment,
  assessing,
  points,
  adjustmentReason,
  error,
  disabled,
  buttonLabel,
  hint,
  onAssess,
  onPointsChange,
  onReasonChange,
}) {
  const analysis = assessment?.analysis;
  const changedPoints = analysis && Number(points) !== analysis.estimated_points;
  const canAssess = !disabled && !assessing && Boolean(String(title || '').trim()) && Boolean(String(description || '').trim());

  return (
    <div className={styles.roadmapAiBox}>
      <div className={styles.roadmapAiBoxTop}>
        <button
          type="button"
          className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
          disabled={!canAssess}
          onClick={onAssess}
        >
          {assessing ? 'Оцениваем…' : analysis ? 'Оценить заново' : buttonLabel || 'Оценить задачу через ИИ'}
        </button>
        {hint && !analysis && <span className={styles.roadmapAiHint}>{hint}</span>}
      </div>
      {error && <p role="alert" className={styles.roadmapAiError}>{error}</p>}
      {analysis && (
        <div className={styles.roadmapAiResult}>
          {analysis.breakdown ? (
            <TaskComplexity analysis={analysis} />
          ) : (
            <p className={styles.roadmapAiHint}>
              Оценка ИИ: <strong>{analysis.estimated_points} б.</strong>
              {analysis.explanation ? ` — ${analysis.explanation}` : ''}
            </p>
          )}
          <label className={styles.field}>
            <span className={styles.fieldLabel}>Баллы за задачу (1–100)</span>
            <input
              type="number"
              min="1"
              max="100"
              step="1"
              required
              className={styles.input}
              value={points}
              disabled={disabled || assessing}
              onChange={(e) => onPointsChange(e.target.value)}
            />
          </label>
          {changedPoints && (
            <label className={styles.field}>
              <span className={styles.fieldLabel}>Причина корректировки баллов *</span>
              <textarea
                rows={2}
                maxLength={1000}
                required
                className={styles.textarea}
                value={adjustmentReason}
                disabled={disabled || assessing}
                onChange={(e) => onReasonChange(e.target.value)}
                placeholder="Поясните, почему скорректировали оценку ИИ…"
              />
            </label>
          )}
        </div>
      )}
    </div>
  );
}

export default function HrRoadmapDetailPage() {
  const { planId } = useParams();
  const navigate = useNavigate();
  const api = useApi();
  const { user } = useAuth();

  const canEdit = canEditHrCatalog(user?.role);
  const timelineMode = canEdit ? 'hr' : 'manager';

  const [plan, setPlan] = useState(null);
  const [mentors, setMentors] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState('');

  // Optional choices panel (draft only)
  const [choicesOpen, setChoicesOpen] = useState(false);
  const [selectedOptionalIds, setSelectedOptionalIds] = useState(new Set());

  // Edit step drawer
  const [editingItem, setEditingItem] = useState(null);
  const [editForm, setEditForm] = useState(null);

  // Add step drawer (HR only)
  const [addDrawerOpen, setAddDrawerOpen] = useState(false);
  const [addForm, setAddForm] = useState(EMPTY_ADD_FORM);
  const [addAssessError, setAddAssessError] = useState('');
  const [editAssessError, setEditAssessError] = useState('');

  // Activation dialog
  const [activateOpen, setActivateOpen] = useState(false);
  const [activateOpts, setActivateOpts] = useState({
    assign_to_role: true,
    create_tasks: true,
    enrol_moodle: true,
    send_email: true,
  });
  const [activationAssessments, setActivationAssessments] = useState({});
  const [assessingAllActivation, setAssessingAllActivation] = useState(false);

  // Archive / Delete confirmations
  const [archiveConfirmOpen, setArchiveConfirmOpen] = useState(false);
  const [deleteConfirmOpen, setDeleteConfirmOpen] = useState(false);
  const [deleteItemTarget, setDeleteItemTarget] = useState(null);

  const syncChoicesFromPlan = useCallback((planData) => {
    const chosen = new Set();
    for (const group of planData?.optional_choices || []) {
      for (const opt of group.options || []) {
        if (opt.selected) chosen.add(opt.criterion_id);
      }
    }
    setSelectedOptionalIds(chosen);
  }, []);

  const loadPlan = useCallback(
    async (signal) => {
      setLoading(true);
      setLoadError('');
      try {
        const [planData, empsData] = await Promise.all([
          api.get(`/hr/roadmaps/${planId}`, signal ? { signal } : {}),
          api.get('/hr/employees', signal ? { signal } : {}).catch(() => []),
        ]);
        if (signal?.aborted) return;
        setPlan(planData);
        syncChoicesFromPlan(planData);
        setMentors(Array.isArray(empsData) ? empsData : []);
        document.title = `${planData.title} | Карты развития`;
      } catch (err) {
        if (!signal?.aborted) {
          setLoadError(err?.message || 'Не удалось загрузить карту развития');
        }
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [api, planId, syncChoicesFromPlan],
  );

  useEffect(() => {
    const controller = new AbortController();
    loadPlan(controller.signal);
    return () => controller.abort();
  }, [loadPlan]);

  useEffect(() => {
    if (!editingItem && !addDrawerOpen && !activateOpen) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape' && !busy) {
        setEditingItem(null);
        setAddDrawerOpen(false);
        setActivateOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [editingItem, addDrawerOpen, activateOpen, busy]);

  const pendingTasksForActivation = useMemo(() => {
    const activeItems = (plan?.items || []).filter((it) => it.status !== 'skipped');
    return activeItems.filter((it) => it.item_type === 'project_task' && !it.linked_task_id);
  }, [plan]);

  const itemCountsForActivation = useMemo(() => {
    const activeItems = (plan?.items || []).filter((it) => it.status !== 'skipped');
    return {
      tasks: pendingTasksForActivation.length,
      courses: activeItems.filter((it) => it.item_type === 'moodle_course' && it.moodle_course_id).length,
    };
  }, [plan, pendingTasksForActivation]);

  const handleRefreshProgress = async () => {
    setBusy(true);
    try {
      const updated = await api.get(`/hr/roadmaps/${planId}`);
      setPlan(updated);
      syncChoicesFromPlan(updated);
      toast.success('Прогресс синхронизирован');
    } catch (err) {
      toast.error(err?.message || 'Не удалось обновить прогресс');
    } finally {
      setBusy(false);
    }
  };

  const handleToggleOptionalOption = async (criterionId) => {
    if (!canEdit || !plan || plan.status !== 'draft') return;
    const next = new Set(selectedOptionalIds);
    if (next.has(criterionId)) next.delete(criterionId);
    else next.add(criterionId);
    setSelectedOptionalIds(next);
    setBusy(true);
    try {
      const updated = await api.put(`/hr/roadmaps/${plan.id}`, {
        regenerate: true,
        selected_optional_criterion_ids: [...next],
      });
      setPlan(updated);
      syncChoicesFromPlan(updated);
      toast.success('Состав шагов и сроки пересчитаны');
    } catch (err) {
      toast.error(err?.message || 'Не удалось пересчитать маршрут');
    } finally {
      setBusy(false);
    }
  };

  const openEditDrawer = (item) => {
    setEditingItem(item);
    setEditAssessError('');
    setEditForm({
      title: item.title || '',
      description: item.description || '',
      planned_start_at: item.planned_start_at ? String(item.planned_start_at).slice(0, 10) : '',
      due_date: item.due_date ? String(item.due_date).slice(0, 10) : '',
      mentor_id: item.mentor_id ? String(item.mentor_id) : '',
      status: item.status || 'pending',
      notes: item.notes || '',
      assessment: null,
      assessing: false,
      points: '',
      adjustmentReason: '',
    });
  };

  const handleAssessEditItem = async () => {
    if (!editingItem || !editForm || !plan) return;
    const taskTitle = (canEdit ? editForm.title : editingItem.title).trim();
    const taskDesc = buildRoadmapTaskDescription(
      plan.title,
      editingItem.competency_name,
      canEdit ? editForm.description : editingItem.description,
    );
    setEditAssessError('');
    setEditForm((prev) => (prev ? { ...prev, assessing: true } : prev));
    try {
      const assessment = await api.post('/manager/tasks/assessment', {
        title: taskTitle,
        description: taskDesc,
      });
      setEditForm((prev) =>
        prev
          ? {
              ...prev,
              assessment,
              points: String(assessment.analysis.estimated_points),
              adjustmentReason: '',
            }
          : prev,
      );
    } catch (err) {
      setEditAssessError(err?.message || 'Не удалось оценить задачу через ИИ');
    } finally {
      setEditForm((prev) => (prev ? { ...prev, assessing: false } : prev));
    }
  };

  const handleSaveStepEdit = async (e) => {
    e.preventDefault();
    if (!editingItem || !editForm) return;
    if (editForm.assessing) {
      toast.error('Дождитесь завершения оценки задачи');
      return;
    }
    if (editForm.due_date < editForm.planned_start_at) {
      toast.error('Дедлайн не может быть раньше даты начала');
      return;
    }
    const payload = {
      planned_start_at: editForm.planned_start_at,
      due_date: editForm.due_date,
      mentor_id: editForm.mentor_id ? Number(editForm.mentor_id) : null,
      notes: editForm.notes,
    };
    const managerCanChangeStatus =
      canEdit ||
      editingItem.item_type === 'project_task' ||
      editingItem.item_type === 'experience';

    if (managerCanChangeStatus) {
      payload.status = editForm.status;
    }
    if (canEdit) {
      payload.title = editForm.title.trim();
      payload.description = editForm.description;
    }
    if (editForm.assessment) {
      try {
        const taskTitle = (canEdit ? editForm.title : editingItem.title).trim();
        const taskDesc = buildRoadmapTaskDescription(
          plan.title,
          editingItem.competency_name,
          canEdit ? editForm.description : editingItem.description,
        );
        payload.assessment = buildOptionalAssessmentPayload({
          title: taskTitle,
          description: taskDesc,
          assessment: editForm.assessment,
          points: editForm.points,
          adjustmentReason: editForm.adjustmentReason,
        });
      } catch (validationErr) {
        toast.error(validationErr.message);
        return;
      }
    }

    setBusy(true);
    try {
      const updated = await api.patch(`/hr/roadmaps/${plan.id}/items/${editingItem.id}`, payload);
      setPlan(updated);
      setEditingItem(null);
      toast.success('Шаг обновлён');
    } catch (err) {
      toast.error(err?.message || 'Не удалось обновить шаг');
    } finally {
      setBusy(false);
    }
  };

  const handleQuickConfirm = async (item) => {
    if (!plan) return;
    setBusy(true);
    try {
      const updated = await api.patch(`/hr/roadmaps/${plan.id}/items/${item.id}`, {
        status: 'completed',
      });
      setPlan(updated);
      toast.success(`Шаг «${item.title}» подтверждён`);
    } catch (err) {
      toast.error(err?.message || 'Не удалось подтвердить шаг');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteStep = async () => {
    if (!plan || !deleteItemTarget) return;
    const target = deleteItemTarget;
    setDeleteItemTarget(null);
    setBusy(true);
    try {
      const updated = await api.delete(`/hr/roadmaps/${plan.id}/items/${target.id}`);
      if (updated) setPlan(updated);
      toast.success('Шаг удалён');
    } catch (err) {
      toast.error(err?.message || 'Не удалось удалить шаг');
    } finally {
      setBusy(false);
    }
  };

  const openAddStepDrawer = () => {
    const startDefault = plan?.start_date || getTodayIsoDate();
    const dueDefault = plan?.target_date || startDefault;
    setAddAssessError('');
    setAddForm({
      ...EMPTY_ADD_FORM,
      planned_start_at: String(startDefault).slice(0, 10),
      due_date: String(dueDefault).slice(0, 10),
      mentor_id: plan?.employee?.manager_id ? String(plan.employee.manager_id) : '',
    });
    setAddDrawerOpen(true);
  };

  const handleAssessAddStep = async () => {
    if (!plan || !addForm.title.trim()) return;
    const taskTitle = addForm.title.trim();
    const taskDesc = buildRoadmapTaskDescription(plan.title, '', addForm.description);
    setAddAssessError('');
    setAddForm((prev) => ({ ...prev, assessing: true }));
    try {
      const assessment = await api.post('/manager/tasks/assessment', {
        title: taskTitle,
        description: taskDesc,
      });
      setAddForm((prev) => ({
        ...prev,
        assessment,
        points: String(assessment.analysis.estimated_points),
        adjustmentReason: '',
      }));
    } catch (err) {
      setAddAssessError(err?.message || 'Не удалось оценить задачу через ИИ');
    } finally {
      setAddForm((prev) => ({ ...prev, assessing: false }));
    }
  };

  const handleAddStepSubmit = async (e) => {
    e.preventDefault();
    if (!plan || !addForm.title.trim()) {
      toast.error('Укажите название шага');
      return;
    }
    if (addForm.assessing) {
      toast.error('Дождитесь завершения оценки задачи');
      return;
    }
    if (addForm.due_date < addForm.planned_start_at) {
      toast.error('Дедлайн не может быть раньше даты начала');
      return;
    }
    let assessmentPayload;
    if (addForm.item_type === 'project_task' && plan.status === 'active' && addForm.assessment) {
      try {
        assessmentPayload = buildOptionalAssessmentPayload({
          title: addForm.title.trim(),
          description: buildRoadmapTaskDescription(plan.title, '', addForm.description),
          assessment: addForm.assessment,
          points: addForm.points,
          adjustmentReason: addForm.adjustmentReason,
        });
      } catch (validationErr) {
        toast.error(validationErr.message);
        return;
      }
    }
    setBusy(true);
    try {
      const updated = await api.post(`/hr/roadmaps/${plan.id}/items`, {
        item_type: addForm.item_type,
        title: addForm.title.trim(),
        description: addForm.description.trim(),
        planned_start_at: addForm.planned_start_at,
        due_date: addForm.due_date,
        mentor_id: addForm.mentor_id ? Number(addForm.mentor_id) : null,
        is_mandatory: addForm.is_mandatory,
        notes: addForm.notes.trim(),
        create_task: true,
        ...(assessmentPayload ? { assessment: assessmentPayload } : {}),
      });
      setPlan(updated);
      setAddDrawerOpen(false);
      toast.success('Шаг добавлен в карту развития');
      if (updated?.task_warning) {
        toast(updated.task_warning, { duration: 6000 });
      }
    } catch (err) {
      toast.error(err?.message || 'Не удалось добавить шаг');
    } finally {
      setBusy(false);
    }
  };

  const openActivateDialog = () => {
    setActivateOpts({
      assign_to_role: !plan?.employee?.is_assigned_to_role,
      create_tasks: true,
      enrol_moodle: true,
      send_email: true,
    });
    setActivationAssessments({});
    setAssessingAllActivation(false);
    setActivateOpen(true);
  };

  const assessActivationTask = async (item) => {
    if (!plan || !item) return;
    const taskTitle = String(item.title || '').trim();
    const taskDesc = buildRoadmapTaskDescription(plan.title, item.competency_name, item.description);
    setActivationAssessments((prev) => ({
      ...prev,
      [item.id]: { ...(prev[item.id] || {}), assessing: true, error: '' },
    }));
    try {
      const assessment = await api.post('/manager/tasks/assessment', {
        title: taskTitle,
        description: taskDesc,
      });
      setActivationAssessments((prev) => ({
        ...prev,
        [item.id]: {
          assessment,
          assessing: false,
          error: '',
          points: String(assessment.analysis.estimated_points),
          adjustmentReason: '',
        },
      }));
    } catch (err) {
      setActivationAssessments((prev) => ({
        ...prev,
        [item.id]: {
          ...(prev[item.id] || {}),
          assessing: false,
          error: err?.message || 'Не удалось оценить задачу через ИИ',
        },
      }));
    }
  };

  const assessAllActivationTasks = async () => {
    if (!pendingTasksForActivation.length) return;
    setAssessingAllActivation(true);
    try {
      for (const item of pendingTasksForActivation) {
        await assessActivationTask(item);
      }
    } finally {
      setAssessingAllActivation(false);
    }
  };

  const handleConfirmActivate = async () => {
    if (!plan) return;
    const anyAssessing = assessingAllActivation || Object.values(activationAssessments).some((entry) => entry?.assessing);
    if (anyAssessing) {
      toast.error('Дождитесь завершения оценки задач через ИИ');
      return;
    }

    const taskAssessmentsPayload = {};
    if (activateOpts.create_tasks) {
      try {
        for (const item of pendingTasksForActivation) {
          const entry = activationAssessments[item.id];
          if (!entry?.assessment) continue;
          taskAssessmentsPayload[item.id] = buildOptionalAssessmentPayload({
            title: item.title,
            description: buildRoadmapTaskDescription(plan.title, item.competency_name, item.description),
            assessment: entry.assessment,
            points: entry.points,
            adjustmentReason: entry.adjustmentReason,
          });
        }
      } catch (validationErr) {
        toast.error(validationErr.message);
        return;
      }
    }

    setBusy(true);
    try {
      const updated = await api.post(`/hr/roadmaps/${plan.id}/activate`, {
        ...activateOpts,
        task_assessments: taskAssessmentsPayload,
      });
      setPlan(updated);
      setActivateOpen(false);
      const rep = updated.activation_report || {};
      const parts = ['Карта развития запущена'];
      if (rep.assigned_to_role) parts.push(`сотрудник назначен на должность «${updated.target_role_title}»`);
      if (rep.tasks_created > 0) parts.push(`создано задач: ${rep.tasks_created}`);
      if (rep.moodle_enrolled > 0) parts.push(`назначено курсов: ${rep.moodle_enrolled}`);
      toast.success(parts.join(' · '));
      if (Array.isArray(rep.moodle_warnings) && rep.moodle_warnings.length > 0) {
        toast(rep.moodle_warnings[0], { duration: 6000 });
      }
      if (Array.isArray(rep.task_warnings) && rep.task_warnings.length > 0) {
        toast(rep.task_warnings[0], { duration: 6000 });
      }
    } catch (err) {
      toast.error(err?.message || 'Не удалось запустить карту развития');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmArchive = async () => {
    if (!plan) return;
    setArchiveConfirmOpen(false);
    setBusy(true);
    try {
      const updated = await api.post(`/hr/roadmaps/${plan.id}/archive`, {});
      setPlan(updated);
      toast.success('Карта развития переведена в архив');
    } catch (err) {
      toast.error(err?.message || 'Не удалось архивировать карту');
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!plan) return;
    setDeleteConfirmOpen(false);
    setBusy(true);
    try {
      await api.delete(`/hr/roadmaps/${plan.id}`);
      toast.success('Карта развития удалена');
      navigate('/hr/roadmaps');
    } catch (err) {
      toast.error(err?.message || 'Не удалось удалить карту');
      setBusy(false);
    }
  };

  if (loading) {
    return (
      <div className={`${styles.page} ${styles.workspacePage}`}>
        <header className={styles.workspaceHeader}>
          <div className={styles.workspaceTopRow}>
            <div className={styles.workspaceTitleBlock}>
              <Link to="/hr/roadmaps" className={styles.profileBackBtn} aria-label="Карты развития">
                <ArrowLeftIcon size={16} />
              </Link>
              <div className={styles.workspaceTitleCopy}>
                <h1 className={styles.workspaceTitle}>Карта развития</h1>
              </div>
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

  if (loadError || !plan) {
    return (
      <div className={`${styles.page} ${styles.workspacePage}`}>
        <header className={styles.workspaceHeader}>
          <div className={styles.workspaceTopRow}>
            <Link to="/hr/roadmaps" className={styles.backLink}>
              <ArrowLeftIcon size={15} /> Карты развития
            </Link>
          </div>
        </header>
        <div className={styles.workspaceBody}>
          <div className={styles.emptyState} role="alert">
            <p className={styles.emptyText}>{loadError || 'Карта развития не найдена.'}</p>
            <Link to="/hr/roadmaps" className={styles.secondaryBtn}>
              Вернуться к реестру
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const emp = plan.employee;
  const isCandidate = Boolean(emp && plan.target_role_id && !emp.is_assigned_to_role);
  const hasOptionalChoices = plan.status === 'draft' && canEdit && (plan.optional_choices || []).length > 0;

  return (
    <div className={`${styles.page} ${styles.workspacePage}`}>
      <header className={`${styles.workspaceHeader} ${styles.detailCompactHeader}`}>
        <div className={styles.workspaceTopRow}>
          <div className={styles.workspaceTitleBlock}>
            <Link to="/hr/roadmaps" className={styles.profileBackBtn} title="Карты развития" aria-label="Карты развития">
              <ArrowLeftIcon size={16} />
            </Link>
            <div className={styles.workspaceTitleCopy}>
              <div className={styles.roadmapDetailHeadingRow}>
                <h1 className={styles.workspaceTitle}>{plan.title}</h1>
                <span className={`${styles.badge} ${getPlanStatusBadgeClass(plan.status)}`}>
                  {ROADMAP_STATUS_LABELS[plan.status] || plan.status}
                </span>
              </div>
              {emp && (
                <p className={styles.roadmapDetailFacts}>
                  <Link to={`/hr/employees/${emp.id}`} className={styles.roadmapDetailEmpLink}>
                    {emp.name}
                  </Link>
                </p>
              )}
            </div>
          </div>

          <div className={styles.workspaceActions}>
            {plan.status === 'draft' && canEdit && (
              <>
                <button
                  type="button"
                  className={styles.secondaryBtn}
                  disabled={busy}
                  onClick={openAddStepDrawer}
                >
                  <PlusIcon size={15} />
                  <span>Добавить шаг</span>
                </button>
                <button
                  type="button"
                  className={styles.secondaryBtn}
                  disabled={busy}
                  onClick={() => setDeleteConfirmOpen(true)}
                >
                  <TrashIcon size={15} />
                  <span>Удалить черновик</span>
                </button>
                <button
                  type="button"
                  className={styles.primaryBtn}
                  disabled={busy}
                  onClick={openActivateDialog}
                >
                  <PlayIcon size={15} />
                  <span>
                    {isCandidate ? 'Запустить и назначить на должность' : 'Запустить маршрут'}
                  </span>
                </button>
              </>
            )}

            {plan.status === 'active' && (
              <>
                <button
                  type="button"
                  className={styles.secondaryBtn}
                  disabled={busy}
                  onClick={handleRefreshProgress}
                >
                  <RefreshIcon size={15} />
                  <span>Обновить прогресс</span>
                </button>
                {canEdit && (
                  <>
                    <button
                      type="button"
                      className={styles.secondaryBtn}
                      disabled={busy}
                      onClick={openAddStepDrawer}
                    >
                      <PlusIcon size={15} />
                      <span>Добавить шаг</span>
                    </button>
                    <button
                      type="button"
                      className={styles.secondaryBtn}
                      disabled={busy}
                      onClick={() => setArchiveConfirmOpen(true)}
                    >
                      В архив
                    </button>
                  </>
                )}
              </>
            )}

            {(plan.status === 'completed' || plan.status === 'archived') && canEdit && (
              <>
                {plan.status === 'completed' && (
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    disabled={busy}
                    onClick={() => setArchiveConfirmOpen(true)}
                  >
                    В архив
                  </button>
                )}
                {plan.status === 'archived' && (
                  <button
                    type="button"
                    className={styles.secondaryBtn}
                    disabled={busy}
                    onClick={() => setDeleteConfirmOpen(true)}
                  >
                    <TrashIcon size={15} />
                    <span>Удалить</span>
                  </button>
                )}
              </>
            )}
          </div>
        </div>
      </header>

      <div className={`${styles.workspaceBody} ${styles.roadmapDetailBody}`}>
        {/* Единая полоса прогресса (без 4 плиток) */}
        <div className={styles.roadmapSummaryStrip}>
          <div className={styles.roadmapSummaryMain}>
            <span className={styles.tabular}>
              Выполнено <strong>{plan.completed_items}</strong> из <strong>{plan.total_items}</strong>{' '}
              {pluralizeRu(plan.total_items, 'шага', 'шагов', 'шагов')}
            </span>
            <div className={styles.roadmapSummaryBarWrap}>
              <div className={styles.roadmapSummaryTrack}>
                <span
                  className={styles.roadmapSummaryFill}
                  style={{
                    width: `${plan.progress_percent}%`,
                    background: plan.progress_percent === 100 ? 'var(--green)' : 'var(--accent)',
                  }}
                />
              </div>
              <strong className={styles.tabular}>{plan.progress_percent}%</strong>
            </div>
            {plan.overdue_items_count > 0 && (
              <span className={styles.roadmapOverdueLabel}>
                Просрочено: {plan.overdue_items_count}
              </span>
            )}
          </div>
          <div className={styles.roadmapSummaryRight}>
            <span className={`${styles.roadmapSummaryDeadline} ${styles.tabular}`}>
              Срок: {formatDateRu(plan.start_date)} – {formatDateRu(plan.target_date)}
            </span>
            {plan.notes && (
              <span className={styles.roadmapSummaryNote}>· {plan.notes}</span>
            )}
          </div>
        </div>

        {/* Блок замены альтернативных опциональных шагов (только в черновике) */}
        {hasOptionalChoices && (
          <section className={styles.roadmapChoicesBand} aria-label="Выбор альтернативных условий">
            <button
              type="button"
              className={styles.roadmapChoicesToggle}
              aria-expanded={choicesOpen}
              onClick={() => setChoicesOpen((prev) => !prev)}
            >
              <span>
                Альтернативные условия по балльным компетенциям ({plan.optional_choices.length})
              </span>
              <ChevronIcon direction={choicesOpen ? 'down' : 'right'} size={16} />
            </button>

            {choicesOpen && (
              <div className={styles.roadmapChoicesBody}>
                {plan.optional_choices.map((group) => {
                  const ptsOk = group.selected_points >= group.points_missing;
                  const cntOk = group.selected_count >= group.count_missing;
                  return (
                    <div key={group.competency_id} className={styles.roadmapChoiceGroup}>
                      <div className={styles.roadmapChoiceGroupHead}>
                        <strong>{group.competency_name}</strong>
                        <span className={`${styles.tabular} ${ptsOk && cntOk ? styles.roadmapSourceDone : styles.roadmapDateOverdue}`}>
                          {group.points_missing > 0 && `Выбрано ${group.selected_points} из ${group.points_missing} б.`}
                          {group.points_missing > 0 && group.count_missing > 0 && ' · '}
                          {group.count_missing > 0 && `Условий: ${group.selected_count} из ${group.count_missing}`}
                        </span>
                      </div>
                      <div className={styles.roadmapChoiceOptions}>
                        {group.options.map((opt) => (
                          <label key={opt.criterion_id} className={styles.roadmapCheckboxRow}>
                            <input
                              type="checkbox"
                              checked={selectedOptionalIds.has(opt.criterion_id)}
                              disabled={busy}
                              onChange={() => handleToggleOptionalOption(opt.criterion_id)}
                            />
                            <span className={styles.roadmapChoiceOptTitle}>{opt.title}</span>
                            <span className={`${styles.roadmapChoiceOptMeta} ${styles.tabular}`}>
                              {ROADMAP_ITEM_TYPE_LABELS[opt.criterion_type] || opt.criterion_type}
                              {' · '}+{opt.points} б.
                              {' · '}~{opt.estimated_days} дн.
                            </span>
                          </label>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        )}

        {/* Основной 4-фазный таймлайн / диаграмма Ганта */}
        <RoadmapTimeline
          plan={plan}
          mode={timelineMode}
          busy={busy}
          onEditItem={openEditDrawer}
          onConfirmItem={handleQuickConfirm}
          onDeleteItem={canEdit ? (it) => setDeleteItemTarget(it) : null}
          onAddItem={canEdit ? openAddStepDrawer : null}
        />
      </div>

      {/* Drawer редактирования шага */}
      {editingItem && editForm && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busy) setEditingItem(null);
          }}
        >
          <div className={styles.drawer} role="dialog" aria-modal="true" aria-labelledby="edit-step-title">
            <div className={styles.drawerHeader}>
              <div className={styles.drawerTitleWrap}>
                <h2 id="edit-step-title" className={styles.drawerTitle}>
                  {canEdit ? 'Редактирование шага' : 'Сроки и контроль шага'}
                </h2>
                <p className={styles.drawerSubtitle}>
                  {ROADMAP_ITEM_TYPE_LABELS[editingItem.item_type] || editingItem.item_type}
                  {editingItem.competency_name ? ` · ${editingItem.competency_name}` : ''}
                </p>
              </div>
              <button
                type="button"
                className={styles.iconBtn}
                disabled={busy}
                onClick={() => setEditingItem(null)}
                aria-label="Закрыть панель"
              >
                <CloseIcon size={18} />
              </button>
            </div>

            <form className={styles.drawerBody} onSubmit={handleSaveStepEdit}>
              {canEdit ? (
                <>
                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Название шага</span>
                    <input
                      type="text"
                      className={styles.input}
                      value={editForm.title}
                      disabled={busy || editForm.assessing}
                      onChange={(e) => {
                        setEditAssessError('');
                        setEditForm({ ...editForm, title: e.target.value, assessment: null, points: '', adjustmentReason: '' });
                      }}
                      required
                    />
                  </label>
                  <label className={styles.field}>
                    <span className={styles.fieldLabel}>Описание / критерий приёмки</span>
                    <textarea
                      className={styles.textarea}
                      rows={2}
                      value={editForm.description}
                      disabled={busy || editForm.assessing}
                      onChange={(e) => {
                        setEditAssessError('');
                        setEditForm({ ...editForm, description: e.target.value, assessment: null, points: '', adjustmentReason: '' });
                      }}
                    />
                  </label>
                </>
              ) : (
                <div className={styles.roadmapReadonlyTitle}>{editingItem.title}</div>
              )}

              {editingItem.item_type === 'project_task' && editingItem.linked_task_id && (
                <div className={styles.roadmapAiSavedBox}>
                  <div className={styles.roadmapAiSavedHead}>
                    <strong>Баллы задачи в календаре</strong>
                    <span className={styles.tabular}>
                      {editingItem.linked_task_estimated_points != null
                        ? `${editingItem.linked_task_estimated_points} б.`
                        : 'Не указаны'}
                    </span>
                  </div>
                  {!editForm.assessment && editingItem.linked_task_ai_analysis?.breakdown && (
                    <TaskComplexity analysis={editingItem.linked_task_ai_analysis} />
                  )}
                  {!editForm.assessment && !editingItem.linked_task_ai_analysis?.breakdown && editingItem.linked_task_ai_analysis?.explanation && (
                    <p className={styles.roadmapAiHint}>{editingItem.linked_task_ai_analysis.explanation}</p>
                  )}
                  {!editForm.assessment && editingItem.linked_task_points_adjustment_reason && (
                    <p className={styles.roadmapAiHint}>
                      Причина корректировки: {editingItem.linked_task_points_adjustment_reason}
                    </p>
                  )}
                  {editingItem.linked_task_status !== 'done' && (
                    <RoadmapTaskAssessmentBox
                      title={canEdit ? editForm.title : editingItem.title}
                      description={buildRoadmapTaskDescription(
                        plan.title,
                        editingItem.competency_name,
                        canEdit ? editForm.description : editingItem.description,
                      )}
                      assessment={editForm.assessment}
                      assessing={editForm.assessing}
                      points={editForm.points}
                      adjustmentReason={editForm.adjustmentReason}
                      error={editAssessError}
                      disabled={busy}
                      buttonLabel="Переоценить через ИИ"
                      onAssess={handleAssessEditItem}
                      onPointsChange={(points) => setEditForm((prev) => (prev ? { ...prev, points } : prev))}
                      onReasonChange={(adjustmentReason) =>
                        setEditForm((prev) => (prev ? { ...prev, adjustmentReason } : prev))
                      }
                    />
                  )}
                </div>
              )}

              <div className={styles.formGrid}>
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Дата начала</span>
                  <input
                    type="date"
                    className={styles.input}
                    value={editForm.planned_start_at}
                    disabled={busy}
                    onChange={(e) => setEditForm({ ...editForm, planned_start_at: e.target.value })}
                    required
                  />
                </label>
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Дедлайн</span>
                  <input
                    type="date"
                    className={styles.input}
                    value={editForm.due_date}
                    disabled={busy}
                    onChange={(e) => setEditForm({ ...editForm, due_date: e.target.value })}
                    required
                  />
                </label>
              </div>

              <label className={styles.field}>
                <span className={styles.fieldLabel}>Наставник / проверяющий</span>
                <select
                  className={styles.select}
                  value={editForm.mentor_id}
                  disabled={busy}
                  onChange={(e) => setEditForm({ ...editForm, mentor_id: e.target.value })}
                >
                  <option value="">Не назначен</option>
                  {mentors.map((m) => (
                    <option key={m.id} value={String(m.id)}>
                      {[m.name || m.email, m.department].filter(Boolean).join(' · ')}
                    </option>
                  ))}
                </select>
              </label>

              {canEdit || editingItem.item_type === 'project_task' || editingItem.item_type === 'experience' ? (
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Статус шага</span>
                  <select
                    className={styles.select}
                    value={editForm.status}
                    disabled={busy}
                    onChange={(e) => setEditForm({ ...editForm, status: e.target.value })}
                  >
                    {Object.entries(ROADMAP_ITEM_STATUS_LABELS).map(([val, lbl]) => (
                      <option key={val} value={val}>{lbl}</option>
                    ))}
                  </select>
                </label>
              ) : (
                <p className={styles.roadmapPreviewMeta}>
                  {editingItem.item_type === 'document'
                    ? 'Подтверждение кадровых документов выполняется HR.'
                    : 'Статус курса Moodle синхронизируется автоматически.'}
                </p>
              )}

              <label className={styles.field}>
                <span className={styles.fieldLabel}>Комментарий</span>
                <textarea
                  className={styles.textarea}
                  rows={3}
                  value={editForm.notes}
                  disabled={busy}
                  onChange={(e) => setEditForm({ ...editForm, notes: e.target.value })}
                  placeholder="Заметка по срокам или приёмке шага…"
                />
              </label>

              <div className={styles.drawerFooter}>
                <button type="button" className={styles.secondaryBtn} disabled={busy} onClick={() => setEditingItem(null)}>
                  Отмена
                </button>
                <button type="submit" className={styles.primaryBtn} disabled={busy}>
                  {busy ? 'Сохранение…' : 'Сохранить'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Drawer добавления шага (HR) */}
      {addDrawerOpen && canEdit && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busy) setAddDrawerOpen(false);
          }}
        >
          <div className={styles.drawer} role="dialog" aria-modal="true" aria-labelledby="add-step-title">
            <div className={styles.drawerHeader}>
              <div className={styles.drawerTitleWrap}>
                <h2 id="add-step-title" className={styles.drawerTitle}>Новый шаг маршрута</h2>
                <p className={styles.drawerSubtitle}>Шаг автоматически попадёт в нужную фазу по своему типу.</p>
              </div>
              <button
                type="button"
                className={styles.iconBtn}
                disabled={busy}
                onClick={() => setAddDrawerOpen(false)}
                aria-label="Закрыть панель"
              >
                <CloseIcon size={18} />
              </button>
            </div>

            <form className={styles.drawerBody} onSubmit={handleAddStepSubmit}>
              <label className={styles.field}>
                <span className={styles.fieldLabel}>Тип шага</span>
                <select
                  className={styles.select}
                  value={addForm.item_type}
                  disabled={busy || addForm.assessing}
                  onChange={(e) => {
                    setAddAssessError('');
                    setAddForm({ ...addForm, item_type: e.target.value, assessment: null, points: '', adjustmentReason: '' });
                  }}
                >
                  {Object.entries(ROADMAP_ITEM_TYPE_LABELS).map(([val, lbl]) => (
                    <option key={val} value={val}>{lbl}</option>
                  ))}
                </select>
              </label>

              <label className={styles.field}>
                <span className={styles.fieldLabel}>Название шага</span>
                <input
                  type="text"
                  className={styles.input}
                  value={addForm.title}
                  disabled={busy || addForm.assessing}
                  onChange={(e) => {
                    setAddAssessError('');
                    setAddForm({ ...addForm, title: e.target.value, assessment: null, points: '', adjustmentReason: '' });
                  }}
                  placeholder="Например: Пройти вводный инструктаж на участке"
                  required
                />
              </label>

              <div className={styles.formGrid}>
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Дата начала</span>
                  <input
                    type="date"
                    className={styles.input}
                    value={addForm.planned_start_at}
                    disabled={busy}
                    onChange={(e) => setAddForm({ ...addForm, planned_start_at: e.target.value })}
                    required
                  />
                </label>
                <label className={styles.field}>
                  <span className={styles.fieldLabel}>Дедлайн</span>
                  <input
                    type="date"
                    className={styles.input}
                    value={addForm.due_date}
                    disabled={busy}
                    onChange={(e) => setAddForm({ ...addForm, due_date: e.target.value })}
                    required
                  />
                </label>
              </div>

              <label className={styles.field}>
                <span className={styles.fieldLabel}>Наставник</span>
                <select
                  className={styles.select}
                  value={addForm.mentor_id}
                  disabled={busy}
                  onChange={(e) => setAddForm({ ...addForm, mentor_id: e.target.value })}
                >
                  <option value="">Не назначен</option>
                  {mentors.map((m) => (
                    <option key={m.id} value={String(m.id)}>
                      {[m.name || m.email, m.department].filter(Boolean).join(' · ')}
                    </option>
                  ))}
                </select>
              </label>

              <label className={styles.field}>
                <span className={styles.fieldLabel}>Описание / критерий приёмки</span>
                <textarea
                  className={styles.textarea}
                  rows={2}
                  value={addForm.description}
                  disabled={busy || addForm.assessing}
                  onChange={(e) => {
                    setAddAssessError('');
                    setAddForm({ ...addForm, description: e.target.value, assessment: null, points: '', adjustmentReason: '' });
                  }}
                />
              </label>

              {addForm.item_type === 'project_task' && plan.status === 'active' && (
                <div className={styles.roadmapAiSavedBox}>
                  <div className={styles.roadmapAiSavedHead}>
                    <strong>AI-оценка задачи для календаря</strong>
                  </div>
                  <RoadmapTaskAssessmentBox
                    title={addForm.title}
                    description={buildRoadmapTaskDescription(plan.title, '', addForm.description)}
                    assessment={addForm.assessment}
                    assessing={addForm.assessing}
                    points={addForm.points}
                    adjustmentReason={addForm.adjustmentReason}
                    error={addAssessError}
                    disabled={busy}
                    hint="Если не оценивать вручную, ИИ рассчитает баллы автоматически при добавлении."
                    onAssess={handleAssessAddStep}
                    onPointsChange={(points) => setAddForm((prev) => ({ ...prev, points }))}
                    onReasonChange={(adjustmentReason) => setAddForm((prev) => ({ ...prev, adjustmentReason }))}
                  />
                </div>
              )}

              <div className={styles.drawerFooter}>
                <button type="button" className={styles.secondaryBtn} disabled={busy} onClick={() => setAddDrawerOpen(false)}>
                  Отмена
                </button>
                <button type="submit" className={styles.primaryBtn} disabled={busy}>
                  {busy ? 'Добавление…' : 'Добавить шаг'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Диалог запуска маршрута с чекбоксами */}
      {activateOpen && (
        <div
          className={styles.backdrop}
          onMouseDown={(e) => {
            if (e.target === e.currentTarget && !busy) setActivateOpen(false);
          }}
        >
          <div
            className={`${styles.roadmapModal} ${activateOpts.create_tasks && pendingTasksForActivation.length > 0 ? styles.roadmapModalWide : ''}`}
            role="dialog"
            aria-modal="true"
            aria-labelledby="activate-roadmap-title"
          >
            <h2 id="activate-roadmap-title" className={styles.roadmapModalTitle}>
              {isCandidate ? 'Запустить маршрут и назначить на должность?' : 'Запустить карту развития в работу?'}
            </h2>
            <p className={styles.roadmapModalText}>
              После запуска карта развития станет видна сотруднику ({emp?.name}) и его руководителю.
            </p>

            <div className={styles.roadmapModalChecks}>
              {isCandidate && (
                <label className={styles.roadmapCheckboxRow}>
                  <input
                    type="checkbox"
                    checked={activateOpts.assign_to_role}
                    disabled={busy}
                    onChange={(e) => setActivateOpts({ ...activateOpts, assign_to_role: e.target.checked })}
                  />
                  <span>Назначить сотрудника на должность «{plan.target_role_title}»</span>
                </label>
              )}

              <label className={styles.roadmapCheckboxRow}>
                <input
                  type="checkbox"
                  checked={activateOpts.create_tasks}
                  disabled={busy}
                  onChange={(e) => setActivateOpts({ ...activateOpts, create_tasks: e.target.checked })}
                />
                <span>
                  Создать практические задачи в трекере с AI-оценкой ({itemCountsForActivation.tasks})
                </span>
              </label>

              <label className={styles.roadmapCheckboxRow}>
                <input
                  type="checkbox"
                  checked={activateOpts.enrol_moodle}
                  disabled={busy}
                  onChange={(e) => setActivateOpts({ ...activateOpts, enrol_moodle: e.target.checked })}
                />
                <span>
                  Зачислить на курсы Moodle ({itemCountsForActivation.courses})
                </span>
              </label>

              <label className={styles.roadmapCheckboxRow}>
                <input
                  type="checkbox"
                  checked={activateOpts.send_email}
                  disabled={busy}
                  onChange={(e) => setActivateOpts({ ...activateOpts, send_email: e.target.checked })}
                />
                <span>Отправить уведомления на почту сотруднику и руководителю</span>
              </label>
            </div>

            {activateOpts.create_tasks && pendingTasksForActivation.length > 0 && (
              <div className={styles.roadmapAiSection}>
                <div className={styles.roadmapAiHeader}>
                  <div>
                    <strong>AI-оценка практических задач</strong>
                    <p className={styles.roadmapAiHint}>
                      Вы можете заранее оценить и скорректировать баллы или запустить сразу — ИИ автоматически оценит оставшиеся задачи.
                    </p>
                  </div>
                  {pendingTasksForActivation.length > 1 && (
                    <button
                      type="button"
                      className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                      disabled={busy || assessingAllActivation}
                      onClick={assessAllActivationTasks}
                    >
                      {assessingAllActivation ? 'Оцениваем…' : 'Оценить все через ИИ'}
                    </button>
                  )}
                </div>

                <div className={styles.roadmapAiTaskList}>
                  {pendingTasksForActivation.map((item) => {
                    const entry = activationAssessments[item.id] || {};
                    const taskDesc = buildRoadmapTaskDescription(plan.title, item.competency_name, item.description);
                    return (
                      <div key={item.id} className={styles.roadmapAiTaskCard}>
                        <div className={styles.roadmapAiTaskTitle}>
                          <span>{item.title}</span>
                          {item.competency_name && <small>{item.competency_name}</small>}
                        </div>
                        <RoadmapTaskAssessmentBox
                          title={item.title}
                          description={taskDesc}
                          assessment={entry.assessment}
                          assessing={Boolean(entry.assessing)}
                          points={entry.points ?? ''}
                          adjustmentReason={entry.adjustmentReason ?? ''}
                          error={entry.error || ''}
                          disabled={busy || assessingAllActivation}
                          onAssess={() => assessActivationTask(item)}
                          onPointsChange={(points) =>
                            setActivationAssessments((prev) => ({
                              ...prev,
                              [item.id]: { ...(prev[item.id] || {}), points },
                            }))
                          }
                          onReasonChange={(adjustmentReason) =>
                            setActivationAssessments((prev) => ({
                              ...prev,
                              [item.id]: { ...(prev[item.id] || {}), adjustmentReason },
                            }))
                          }
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            <div className={styles.roadmapModalActions}>
              <button
                type="button"
                className={styles.secondaryBtn}
                disabled={busy}
                onClick={() => setActivateOpen(false)}
              >
                Отмена
              </button>
              <button
                type="button"
                className={styles.primaryBtn}
                disabled={busy}
                onClick={handleConfirmActivate}
              >
                <PlayIcon size={15} />
                <span>{busy ? 'Запуск…' : 'Запустить'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={archiveConfirmOpen}
        title="Перевести карту развития в архив?"
        message="Карта перестанет отображаться у сотрудника как активная, но вся история шагов и подтверждённых компетенций сохранится."
        confirmLabel="В архив"
        onConfirm={handleConfirmArchive}
        onCancel={() => setArchiveConfirmOpen(false)}
      />

      <ConfirmDialog
        open={deleteConfirmOpen}
        title="Удалить карту развития?"
        message="Карта развития и все её шаги будут удалены без возможности восстановления."
        confirmLabel="Удалить"
        danger
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteConfirmOpen(false)}
      />

      <ConfirmDialog
        open={Boolean(deleteItemTarget)}
        title="Удалить шаг из маршрута?"
        message={deleteItemTarget ? `Шаг «${deleteItemTarget.title}» будет удалён, а плановый срок карты пересчитается.` : ''}
        confirmLabel="Удалить"
        danger
        onConfirm={handleDeleteStep}
        onCancel={() => setDeleteItemTarget(null)}
      />
    </div>
  );
}
