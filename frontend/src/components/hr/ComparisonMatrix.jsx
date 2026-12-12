import React from 'react';
import { Link } from 'react-router-dom';
import { RouteIcon } from '../DashboardIcons.jsx';
import { getInitials, pluralizeRu } from '../../utils/hrCompetencies.js';
import { formatCellFact } from '../../utils/hrGapAnalysis.js';
import { formatRoadmapBadgeText } from '../../utils/hrRoadmaps.js';
import styles from '../../styles/HrWorkspace.module.css';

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

function Readiness({ row }) {
  const { readiness_percent: percent, gaps_summary: { total_blocking_gaps: gaps } } = row;
  if (percent == null) return <span className={styles.cellSecondary}>—</span>;
  const color = percent === 100 ? 'green' : percent >= 50 ? 'amber' : 'red';
  return (
    <div className={styles.readiness}>
      <div className={styles.readinessTop}>
        <strong>{percent}%</strong>
        <span className={styles.readinessGaps}>
          {gaps ? `${gaps} ${pluralizeRu(gaps, 'пробел', 'пробела', 'пробелов')}` : 'Готов'}
        </span>
      </div>
      <div className={styles.compThinBar}>
        <span style={{ width: `${percent}%`, background: `var(--dot-${color})` }} />
      </div>
    </div>
  );
}

function QuarterPieGlyph({ quarters, arcColor = 'var(--green)', fillColor = 'var(--pie-fill)' }) {
  // 1..3 заполненных четверти (по часовой стрелке от 12:00)
  const q = Math.max(0, Math.min(3, quarters));
  const wedgePaths = [
    'M 18 18 L 18 4.5 A 13.5 13.5 0 0 1 31.5 18 Z',
    'M 18 18 L 31.5 18 A 13.5 13.5 0 0 1 18 31.5 Z',
    'M 18 18 L 18 31.5 A 13.5 13.5 0 0 1 4.5 18 Z',
  ];
  const arcPaths = {
    1: 'M 18 2 A 16 16 0 0 1 34 18',
    2: 'M 18 2 A 16 16 0 0 1 18 34',
    3: 'M 18 2 A 16 16 0 1 1 2 18',
  };
  return (
    <svg width="32" height="32" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <circle cx="18" cy="18" r="13.5" fill="var(--pie-track)" />
      {wedgePaths.slice(0, q).map((d, idx) => (
        <path key={idx} d={d} fill={fillColor} />
      ))}
      <path d="M 18 4 V 32 M 4 18 H 32" stroke="var(--pie-divider)" strokeWidth="2" />
      {q > 0 && (
        <path
          d={arcPaths[q]}
          stroke={arcColor}
          strokeWidth="2"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
}

function CheckGlyph({ hasBonus = false }) {
  return (
    <svg width="32" height="32" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      {hasBonus && (
        <circle cx="18" cy="18" r="16" stroke="var(--green)" strokeWidth="1.5" strokeOpacity="0.6" />
      )}
      <circle cx="18" cy="18" r="13.5" fill="var(--green-soft)" />
      <path
        d="M 12.2 18.4 L 16.2 22.2 L 24 14.2"
        stroke="var(--green)"
        strokeWidth="2.3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function AlertGlyph({ tone = 'red' }) {
  const isRed = tone === 'red';
  return (
    <svg width="32" height="32" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <circle
        cx="18"
        cy="18"
        r="16"
        stroke={isRed ? 'var(--red)' : 'var(--dot-amber)'}
        strokeWidth="1.5"
        strokeOpacity="0.65"
      />
      <circle cx="18" cy="18" r="13.5" fill={isRed ? 'var(--red)' : 'var(--amber-soft)'} />
      <path
        d="M 18 11.5 V 19.5"
        stroke={isRed ? '#ffffff' : 'var(--amber)'}
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <circle cx="18" cy="24" r="1.5" fill={isRed ? '#ffffff' : 'var(--amber)'} />
    </svg>
  );
}

function ClockGlyph({ tone = 'red' }) {
  const isRed = tone === 'red';
  const fg = isRed ? '#ffffff' : 'var(--amber)';
  return (
    <svg width="32" height="32" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <circle
        cx="18"
        cy="18"
        r="16"
        stroke={isRed ? 'var(--red)' : 'var(--dot-amber)'}
        strokeWidth="1.5"
        strokeOpacity="0.65"
      />
      <circle cx="18" cy="18" r="13.5" fill={isRed ? 'var(--red)' : 'var(--amber-soft)'} />
      <circle cx="18" cy="18" r="7.5" stroke={fg} strokeWidth="1.7" />
      <path d="M 18 14 V 18.2 L 20.8 19.8" stroke={fg} strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function percentToQuarters(percent) {
  if (percent >= 68) return 3;
  if (percent >= 38) return 2;
  return 1;
}

function FormalResult({ formal, onClick }) {
  const { mismatch, matched, total, mismatch_reasons: reasons, missing_data: missing } = formal;
  let glyph;
  let tooltip;
  if (mismatch) {
    glyph = <AlertGlyph tone="red" />;
    tooltip = `Не подходит: ${reasons.join(', ')}`;
  } else if (missing) {
    const pct = total > 0 ? Math.round((matched / total) * 100) : 0;
    glyph = matched > 0
      ? <QuarterPieGlyph quarters={percentToQuarters(pct)} arcColor="var(--dot-amber)" />
      : <AlertGlyph tone="amber" />;
    tooltip = `${matched}/${total} · нет данных`;
  } else {
    glyph = <CheckGlyph />;
    tooltip = `Соответствует (${matched}/${total})`;
  }
  return (
    <button
      type="button"
      className={styles.statusOrbBtn}
      onClick={onClick}
      title={tooltip}
      aria-label={`Формальные требования: ${tooltip}`}
    >
      {glyph}
    </button>
  );
}

function CompetencyCell({ comp, onClick }) {
  const fact = formatCellFact(comp);
  const issues = (comp.criteria || []).map((c) => c.document_issue).filter(Boolean);
  const hasExpiredDoc = issues.some((msg) => msg.toLowerCase().includes('истёк'));
  const hasPendingDoc = !hasExpiredDoc && issues.some((msg) => msg.toLowerCase().includes('проверке'));

  let glyph;
  if (comp.status === 'reached') {
    glyph = <CheckGlyph hasBonus={Boolean(comp.strength_bonus_points)} />;
  } else if (hasExpiredDoc) {
    glyph = <ClockGlyph tone="red" />;
  } else if (comp.status === 'in_progress') {
    glyph = hasPendingDoc && comp.progress_percent === 0
      ? <ClockGlyph tone="amber" />
      : <QuarterPieGlyph quarters={percentToQuarters(comp.progress_percent)} />;
  } else if (comp.is_required) {
    glyph = <AlertGlyph tone="red" />;
  } else {
    glyph = <QuarterPieGlyph quarters={0} />;
  }

  const labelParts = [
    [comp.name, comp.grade_label].filter(Boolean).join(' · '),
    `${comp.progress_percent}%`,
    hasExpiredDoc ? 'Срок документа истёк' : fact,
  ].filter(Boolean);
  const tooltip = labelParts.join(' — ');

  return (
    <button
      type="button"
      className={styles.statusOrbBtn}
      onClick={onClick}
      title={tooltip}
      aria-label={tooltip}
    >
      {glyph}
    </button>
  );
}

export default function ComparisonMatrix({
  role,
  rows,
  selectedIds,
  select,
  busy,
  onAssign,
  onUnassign,
  onCreateRoadmap,
  onOpen,
}) {
  const selectedCount = rows.filter((r) => selectedIds.has(r.user_id)).length;
  const showActionsColumn = Boolean(
    onAssign || onUnassign || onCreateRoadmap || rows.some((r) => Boolean(r.roadmap)),
  );
  const profileLinkState = {
    backTo: `/hr/staffing/${role.id}/compare`,
    backLabel: `${role.title} · Сравнение`,
  };

  return (
    <div className={styles.compareMatrixWrap} aria-busy={busy}>
      <table className={`${styles.dataTable} ${styles.compareMatrix}`} aria-label="Сравнение сотрудников и кандидатов">
        <thead>
          <tr>
            <th>
              <input
                type="checkbox"
                aria-label="Выбрать всех видимых"
                checked={selectedCount === rows.length}
                ref={(el) => {
                  if (el) el.indeterminate = selectedCount > 0 && selectedCount < rows.length;
                }}
                onChange={(e) => select(rows.map((r) => r.user_id), e.target.checked)}
              />
            </th>
            <th className={styles.stickyEmployee}>Сотрудник</th>
            <th>Готовность</th>
            {role.has_formal_requirements && (
              <th className={styles.formalColumn}>
                Формальные<br />требования
              </th>
            )}
            {role.competencies.map((comp) => (
              <th key={comp.competency_id} className={styles.comparisonColumn}>
                <span className={comp.is_required ? styles.cellPrimary : ''}>
                  {comp.name}
                  {comp.is_required && (
                    <span
                      className={styles.requiredStar}
                      title="Обязательная компетенция"
                      aria-label="Обязательная"
                    >
                      *
                    </span>
                  )}
                </span>
                {comp.grade_label && (
                  <span className={styles.cellSecondary}>{comp.grade_label}</span>
                )}
              </th>
            ))}
            {showActionsColumn && <th className={styles.alignRight}>Действия</th>}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={row.user_id}
              aria-selected={selectedIds.has(row.user_id)}
              className={styles.compareRowClickable}
              onClick={() => onOpen(row.user_id)}
            >
              <td onClick={(e) => e.stopPropagation()}>
                <input
                  type="checkbox"
                  aria-label={`Выбрать: ${row.name}`}
                  checked={selectedIds.has(row.user_id)}
                  onChange={(e) => select([row.user_id], e.target.checked)}
                />
              </td>
              <td className={styles.stickyEmployee}>
                <div className={styles.employeeCell}>
                  <Link
                    to={`/hr/employees/${row.user_id}`}
                    state={profileLinkState}
                    className={styles.avatarLink}
                    aria-label={`Открыть профиль: ${row.name}`}
                    onClick={(e) => e.stopPropagation()}
                  >
                    <span
                      className={styles.employeesAvatarCircle}
                      style={{ background: avatarColorFor(row.user_id || row.name) }}
                      aria-hidden="true"
                    >
                      {getInitials(row.first_name, row.last_name, row.name)}
                    </span>
                  </Link>
                  <div>
                    <Link
                      className={styles.cellPrimary}
                      to={`/hr/employees/${row.user_id}`}
                      state={profileLinkState}
                      onClick={(e) => e.stopPropagation()}
                    >
                      {row.name}
                    </Link>
                    <span className={styles.cellSecondary}>
                      {row.is_assigned_to_role && (
                        <span className={`${styles.badge} ${styles.badgeNeutral}`}>На роли</span>
                      )}
                      {[!row.is_assigned_to_role && (row.current_role_title || row.position), row.department]
                        .filter(Boolean)
                        .join(' · ')}
                    </span>
                  </div>
                </div>
              </td>
              <td><Readiness row={row} /></td>
              {role.has_formal_requirements && (
                <td className={styles.compareOrbTd}>
                  <FormalResult
                    formal={row.formal}
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpen(row.user_id);
                    }}
                  />
                </td>
              )}
              {row.competencies.map((comp) => (
                <td key={comp.competency_id} className={styles.compareOrbTd}>
                  <CompetencyCell
                    comp={comp}
                    onClick={(e) => {
                      e.stopPropagation();
                      onOpen(row.user_id, comp.competency_id);
                    }}
                  />
                </td>
              ))}
              {showActionsColumn && (
                <td onClick={(e) => e.stopPropagation()}>
                  <div className={styles.compareActions}>
                    {row.roadmap ? (
                      <Link
                        to={`/hr/roadmaps/${row.roadmap.id}`}
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm} ${styles.roadmapIconActionBtn} ${styles.roadmapMatrixIconLink}`}
                        title={formatRoadmapBadgeText(row.roadmap)}
                        aria-label={formatRoadmapBadgeText(row.roadmap)}
                      >
                        <RouteIcon size={14} />
                        {row.roadmap.status === 'active' && (
                          <span className={styles.roadmapCornerCount} aria-hidden="true">1</span>
                        )}
                        {row.roadmap.status === 'draft' && (
                          <span className={`${styles.roadmapCornerCount} ${styles.roadmapCornerCountDraft}`} aria-hidden="true">1</span>
                        )}
                      </Link>
                    ) : onCreateRoadmap && (row.gaps_summary?.total_blocking_gaps || 0) > 0 ? (
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm} ${styles.roadmapIconActionBtn}`}
                        disabled={busy}
                        title="Сформировать маршрут"
                        aria-label={`Сформировать маршрут для ${row.name}`}
                        onClick={() => onCreateRoadmap(row)}
                      >
                        <RouteIcon size={14} />
                      </button>
                    ) : null}

                    {onAssign && !row.is_assigned_to_role && (
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm}`}
                        disabled={busy}
                        onClick={() => onAssign(row)}
                      >
                        Назначить
                      </button>
                    )}
                    {onUnassign && row.is_assigned_to_role && (
                      <button
                        type="button"
                        className={`${styles.secondaryBtn} ${styles.secondaryBtnSm} ${styles.unassignBtn}`}
                        disabled={busy}
                        title="Убрать с должности"
                        onClick={() => onUnassign(row)}
                      >
                        Снять
                      </button>
                    )}
                  </div>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
