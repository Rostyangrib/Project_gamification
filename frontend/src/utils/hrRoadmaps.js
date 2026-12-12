export const ROADMAP_PHASE_ORDER = ['documents', 'theory', 'practice', 'mentorship'];

export const ROADMAP_PHASE_LABELS = {
  documents: 'Документы и допуски',
  theory: 'Теория и ТБ (Moodle)',
  practice: 'Практические задания',
  mentorship: 'Опыт и наставничество',
};

export const ROADMAP_STATUS_LABELS = {
  draft: 'Черновик',
  active: 'Активен',
  completed: 'Завершён',
  archived: 'Архив',
};

export const ROADMAP_ITEM_STATUS_LABELS = {
  pending: 'Ожидает',
  in_progress: 'В работе',
  completed: 'Выполнено',
  skipped: 'Пропущен',
};

export const ROADMAP_ITEM_TYPE_LABELS = {
  document: 'Документ',
  moodle_course: 'Курс Moodle',
  project_task: 'Практическая задача',
  experience: 'Стажировка / опыт',
};

export const TASK_STATUS_LABELS = {
  todo: 'К выполнению',
  in_progress: 'В работе',
  'hold done': 'На проверке',
  done: 'Выполнено',
  wasted: 'Просрочено',
};

const MS_PER_DAY = 24 * 60 * 60 * 1000;

export function parseIsoDateUtc(isoStr) {
  if (!isoStr || typeof isoStr !== 'string') return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoStr.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (!year || month < 1 || month > 12 || day < 1 || day > 31) return null;
  return Date.UTC(year, month - 1, day);
}

export function formatShortDateRu(isoStr) {
  if (!isoStr || typeof isoStr !== 'string') return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoStr.trim());
  if (!match) return isoStr;
  return `${match[3]}.${match[2]}`;
}

export function formatDateRangeRu(startIso, endIso) {
  const s = formatShortDateRu(startIso);
  const e = formatShortDateRu(endIso);
  if (s === '—' && e === '—') return '—';
  if (s === '—') return `до ${e}`;
  if (e === '—') return `с ${s}`;
  if (s === e) return s;
  return `${s} – ${e}`;
}

export function computeBarPosition(planStart, planEnd, itemStart, itemEnd) {
  const pStart = parseIsoDateUtc(planStart);
  const pEnd = parseIsoDateUtc(planEnd);
  const iStart = parseIsoDateUtc(itemStart);
  const iEnd = parseIsoDateUtc(itemEnd);

  if (pStart === null || pEnd === null || iStart === null || iEnd === null) {
    return { leftPercent: 0, widthPercent: 100 };
  }

  const totalSpan = Math.max(MS_PER_DAY, pEnd - pStart);
  const clampedStart = Math.min(Math.max(iStart, pStart), pEnd);
  const clampedEnd = Math.min(Math.max(iEnd, clampedStart), pEnd);

  const rawLeft = ((clampedStart - pStart) / totalSpan) * 100;
  const rawWidth = ((clampedEnd - clampedStart) / totalSpan) * 100;

  const minWidth = 6;
  const widthPercent = Math.min(100, Math.max(minWidth, Math.round(rawWidth * 10) / 10));
  const leftPercent = Math.min(
    Math.max(0, 100 - widthPercent),
    Math.max(0, Math.round(rawLeft * 10) / 10),
  );

  return { leftPercent, widthPercent };
}

export function groupItemsByPhase(items) {
  const list = Array.isArray(items) ? items : [];
  const buckets = new Map(ROADMAP_PHASE_ORDER.map((phase) => [phase, []]));

  for (const item of list) {
    const phase = buckets.has(item?.phase) ? item.phase : 'practice';
    buckets.get(phase).push(item);
  }

  return ROADMAP_PHASE_ORDER
    .map((phase) => {
      const phaseItems = buckets.get(phase);
      const activeItems = phaseItems.filter((it) => it.status !== 'skipped');
      const completedCount = activeItems.filter((it) => it.status === 'completed').length;
      return {
        phase,
        label: ROADMAP_PHASE_LABELS[phase] || phase,
        items: phaseItems,
        completedCount,
        totalCount: activeItems.length,
      };
    })
    .filter((group) => group.items.length > 0);
}

export function formatRoadmapBadgeText(roadmap) {
  if (!roadmap) return '';
  if (roadmap.status === 'draft') return 'Маршрут · Черновик';
  if (roadmap.status === 'completed') return 'Маршрут · Завершён';
  return `Маршрут · ${roadmap.completed_items ?? 0}/${roadmap.total_items ?? 0}`;
}

export function getTodayIsoDate() {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, '0');
  const d = String(now.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

const WEEKDAY_SHORT_RU = ['Вс', 'Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб'];
const MONTH_SHORT_RU = ['янв', 'фев', 'мар', 'апр', 'май', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];
const MONTH_FULL_RU = [
  'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
  'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь',
];

function utcMsToIso(ms) {
  const dt = new Date(ms);
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const d = String(dt.getUTCDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

function startOfIsoWeekUtc(ms) {
  const dt = new Date(ms);
  const dow = dt.getUTCDay(); // 0=Sun..6=Sat
  const offset = dow === 0 ? -6 : 1 - dow;
  return Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth(), dt.getUTCDate() + offset);
}

function getIsoWeekNumber(ms) {
  const dt = new Date(ms);
  const dayNum = dt.getUTCDay() || 7;
  dt.setUTCDate(dt.getUTCDate() + 4 - dayNum);
  const yearStart = Date.UTC(dt.getUTCFullYear(), 0, 1);
  return Math.ceil((((dt.getTime() - yearStart) / MS_PER_DAY) + 1) / 7);
}

export function formatGanttDueDate(isoStr) {
  const ms = parseIsoDateUtc(isoStr);
  if (ms === null) return '—';
  const dt = new Date(ms);
  return `${dt.getUTCDate()} ${MONTH_SHORT_RU[dt.getUTCMonth()]}`;
}

export function computePhaseSpan(items) {
  let minMs = null;
  let maxMs = null;
  for (const item of items || []) {
    if (item?.status === 'skipped') continue;
    const s = parseIsoDateUtc(item?.planned_start_at);
    const e = parseIsoDateUtc(item?.due_date);
    if (s !== null && (minMs === null || s < minMs)) minMs = s;
    if (e !== null && (maxMs === null || e > maxMs)) maxMs = e;
  }
  if (minMs === null || maxMs === null) return null;
  return { startIso: utcMsToIso(minMs), endIso: utcMsToIso(Math.max(minMs, maxMs)) };
}

export function buildGanttTimeline(plan, scale = 'day', todayIso = getTodayIsoDate()) {
  const todayMs = parseIsoDateUtc(todayIso);
  const candidateStarts = [];
  const candidateEnds = [];

  const planStart = parseIsoDateUtc(plan?.start_date);
  const planEnd = parseIsoDateUtc(plan?.target_date);
  if (planStart !== null) candidateStarts.push(planStart);
  if (planEnd !== null) candidateEnds.push(planEnd);

  for (const item of plan?.items || []) {
    const s = parseIsoDateUtc(item?.planned_start_at);
    const e = parseIsoDateUtc(item?.due_date);
    if (s !== null) candidateStarts.push(s);
    if (e !== null) candidateEnds.push(e);
  }

  const fallbackMs = todayMs ?? Date.UTC(2026, 0, 1);
  const rawMin = candidateStarts.length ? Math.min(...candidateStarts) : fallbackMs;
  const rawMax = candidateEnds.length ? Math.max(...candidateEnds) : rawMin + 14 * MS_PER_DAY;

  if (scale === 'week') {
    const colWidthPx = 112;
    const firstWeek = startOfIsoWeekUtc(rawMin - 7 * MS_PER_DAY);
    const minLastWeek = firstWeek + 7 * 7 * MS_PER_DAY;
    const lastWeek = Math.max(minLastWeek, startOfIsoWeekUtc(rawMax + 7 * MS_PER_DAY));

    const columns = [];
    const groups = [];
    for (let wStart = firstWeek; wStart <= lastWeek; wStart += 7 * MS_PER_DAY) {
      const wEnd = wStart + 6 * MS_PER_DAY;
      const dtStart = new Date(wStart);
      const dtEnd = new Date(wEnd);
      const weekNum = getIsoWeekNumber(wStart);
      const isCurrentWeek = todayMs !== null && todayMs >= wStart && todayMs <= wEnd;
      columns.push({
        key: utcMsToIso(wStart),
        startMs: wStart,
        endMs: wEnd + MS_PER_DAY,
        label: `${dtStart.getUTCDate()} ${MONTH_SHORT_RU[dtStart.getUTCMonth()]} – ${dtEnd.getUTCDate()} ${MONTH_SHORT_RU[dtEnd.getUTCMonth()]}`,
        subLabel: `Н${weekNum}`,
        isWeekend: false,
        isToday: isCurrentWeek,
      });

      const monthKey = `${dtStart.getUTCFullYear()}-${dtStart.getUTCMonth()}`;
      const monthLabel = `${MONTH_FULL_RU[dtStart.getUTCMonth()]} ${dtStart.getUTCFullYear()}`;
      const prevGroup = groups[groups.length - 1];
      if (prevGroup && prevGroup.key === monthKey) {
        prevGroup.span += 1;
      } else {
        groups.push({ key: monthKey, label: monthLabel, span: 1 });
      }
    }

    const rangeStartMs = columns[0].startMs;
    const rangeEndMs = columns[columns.length - 1].endMs;
    const totalMs = Math.max(MS_PER_DAY, rangeEndMs - rangeStartMs);
    const totalWidthPx = columns.length * colWidthPx;
    const todayOffsetPx =
      todayMs !== null && todayMs >= rangeStartMs && todayMs < rangeEndMs
        ? Math.round(((todayMs - rangeStartMs + MS_PER_DAY * 0.5) / totalMs) * totalWidthPx)
        : null;

    return {
      scale,
      colWidthPx,
      totalWidthPx,
      rangeStartMs,
      rangeEndMs,
      totalMs,
      columns,
      groups,
      todayOffsetPx,
    };
  }

  // Day scale (default) — matches ClickUp-style 2-tier week + day grid
  const colWidthPx = 46;
  const paddedStart = rawMin - 2 * MS_PER_DAY;
  const firstDay = startOfIsoWeekUtc(paddedStart);
  const minEnd = firstDay + 20 * MS_PER_DAY;
  const paddedEnd = Math.max(minEnd, rawMax + 4 * MS_PER_DAY);
  // Align end to Sunday of that week
  const endWeekStart = startOfIsoWeekUtc(paddedEnd);
  const lastDay = endWeekStart + 6 * MS_PER_DAY;

  const columns = [];
  const groups = [];
  for (let dMs = firstDay; dMs <= lastDay; dMs += MS_PER_DAY) {
    const dt = new Date(dMs);
    const dow = dt.getUTCDay();
    const isWeekend = dow === 0 || dow === 6;
    const iso = utcMsToIso(dMs);
    columns.push({
      key: iso,
      startMs: dMs,
      endMs: dMs + MS_PER_DAY,
      label: `${WEEKDAY_SHORT_RU[dow]} ${dt.getUTCDate()}`,
      isWeekend,
      isToday: todayMs !== null && dMs === todayMs,
    });

    const wStart = startOfIsoWeekUtc(dMs);
    const wKey = utcMsToIso(wStart);
    const prevGroup = groups[groups.length - 1];
    if (prevGroup && prevGroup.key === wKey) {
      prevGroup.span += 1;
    } else {
      const wEndDt = new Date(wStart + 6 * MS_PER_DAY);
      const wStartDt = new Date(wStart);
      const sameMonth = wStartDt.getUTCMonth() === wEndDt.getUTCMonth();
      const rangeStr = sameMonth
        ? `${wStartDt.getUTCDate()}–${wEndDt.getUTCDate()} ${MONTH_SHORT_RU[wStartDt.getUTCMonth()]}`
        : `${wStartDt.getUTCDate()} ${MONTH_SHORT_RU[wStartDt.getUTCMonth()]} – ${wEndDt.getUTCDate()} ${MONTH_SHORT_RU[wEndDt.getUTCMonth()]}`;
      groups.push({
        key: wKey,
        label: rangeStr,
        span: 1,
      });
    }
  }

  const rangeStartMs = columns[0].startMs;
  const rangeEndMs = columns[columns.length - 1].endMs;
  const totalMs = Math.max(MS_PER_DAY, rangeEndMs - rangeStartMs);
  const totalWidthPx = columns.length * colWidthPx;
  const todayOffsetPx =
    todayMs !== null && todayMs >= rangeStartMs && todayMs < rangeEndMs
      ? Math.round(((todayMs - rangeStartMs + MS_PER_DAY * 0.5) / totalMs) * totalWidthPx)
      : null;

  return {
    scale: 'day',
    colWidthPx,
    totalWidthPx,
    rangeStartMs,
    rangeEndMs,
    totalMs,
    columns,
    groups,
    todayOffsetPx,
  };
}

export function computeGanttBarGeometry(timeline, startIso, endIso) {
  if (!timeline) return null;
  const sMs = parseIsoDateUtc(startIso);
  const eMs = parseIsoDateUtc(endIso);
  if (sMs === null || eMs === null) return null;

  const { rangeStartMs, rangeEndMs, totalMs, totalWidthPx, colWidthPx } = timeline;
  const clampedStart = Math.max(rangeStartMs, Math.min(sMs, rangeEndMs - MS_PER_DAY));
  // Inclusive of the end day (+1 day)
  const effectiveEnd = Math.max(clampedStart + MS_PER_DAY, Math.min(eMs + MS_PER_DAY, rangeEndMs));

  const leftPx = Math.round(((clampedStart - rangeStartMs) / totalMs) * totalWidthPx);
  const rawWidth = Math.round(((effectiveEnd - clampedStart) / totalMs) * totalWidthPx);
  const minWidth = Math.max(18, Math.round(colWidthPx * 0.55));
  const widthPx = Math.min(totalWidthPx - leftPx, Math.max(minWidth, rawWidth));

  return { leftPx, widthPx };
}
