import React from 'react';
import { BookIcon, ChecklistIcon, ClockIcon, DocumentIcon } from '../DashboardIcons.jsx';
import { CRITERION_STATUS_LABELS, DOC_STATUS_LABELS } from '../../utils/hrCompetencies.js';
import styles from '../../styles/HrWorkspace.module.css';

const CRITERION_ICONS = {
  moodle_course: BookIcon,
  project_task: ChecklistIcon,
  experience: ClockIcon,
  document: DocumentIcon,
};

function formatCriterionStatus(criterion) {
  if (criterion.effective_source === 'moodle') {
    const progress = criterion.moodle_progress ?? (criterion.status === 'completed' ? 100 : 0);
    return `Moodle · ${Math.round(progress)}%`;
  }
  if (criterion.document_issue) return criterion.document_issue;
  if (criterion.status === 'completed') {
    return criterion.effective_source === 'document' ? 'Документ · проверен' : 'Подтверждено HR';
  }
  return CRITERION_STATUS_LABELS[criterion.status] || CRITERION_STATUS_LABELS.not_started;
}

export default function EmployeeCompetencyDetails({
  competency,
  documents,
  canEdit,
  updatingCriterionId,
  onCriterionUpdate,
}) {
  return (
    <div className={styles.tableScroll}>
      <table
        className={`${styles.dataTable} ${styles.compCriteriaTable}`}
      >
        <thead>
          <tr>
            <th scope="col">Подтверждение</th>
            <th scope="col">Статус и источник</th>
            {canEdit && <th scope="col">Управление</th>}
          </tr>
        </thead>
        <tbody>
          {(competency.criteria || []).map((crit) => {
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
                <td className={styles.criterionStatusText}>{formatCriterionStatus(crit)}</td>
                {canEdit && (
                  <td>
                    <div className={styles.criterionControlStack}>
                      <select
                        className={`${styles.select} ${styles.selectCompact}`}
                        value={isMoodleAutoDone ? 'completed' : crit.manual_status}
                        disabled={isBusy || isMoodleAutoDone}
                        onChange={(e) =>
                          onCriterionUpdate(
                            crit,
                            e.target.value,
                            crit.document_id,
                          )
                        }
                        aria-label={`Статус подтверждения ${crit.title}`}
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
                            onCriterionUpdate(crit, nextStatus, nextDocId);
                          }}
                          aria-label={`Документ для подтверждения ${crit.title}`}
                        >
                          <option value="">Без документа</option>
                          {documents.map((doc) => (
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
  );
}
