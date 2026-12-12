export function filterComparisonRows(rows, {
  scope = 'all', search = '', departmentId = '', status = '', selectedIds = new Set(),
} = {}) {
  const needle = search.trim().toLowerCase();
  return rows.filter((row) => {
    if (scope === 'assigned' && !row.is_assigned_to_role) return false;
    if (scope === 'candidates' && row.is_assigned_to_role) return false;
    if (scope === 'selected' && !selectedIds.has(row.user_id)) return false;
    if (departmentId !== '' && String(row.department_id) !== String(departmentId)) return false;
    if (status && row.readiness_status !== status) return false;
    return !needle || [row.name, row.email, row.department, [row.last_name, row.first_name].join(' ')]
      .some((value) => value?.toLowerCase().includes(needle));
  });
}

export function sortComparisonRows(rows, sort = 'readiness') {
  // При равенстве сохраняем порядок API с учётом формальных требований и бонусов.
  return [...rows].sort((a, b) => {
    if (sort === 'name') return a.name.localeCompare(b.name, 'ru');
    if (sort === 'gaps') return a.gaps_summary.total_blocking_gaps - b.gaps_summary.total_blocking_gaps;
    return (b.readiness_percent ?? -1) - (a.readiness_percent ?? -1);
  });
}

export function computeComparisonSummary(rows) {
  const summary = { ready: 0, partial: 0, gap: 0, average: null };
  let total = 0;
  let count = 0;
  for (const row of rows) {
    summary[row.readiness_status]++;
    if (row.readiness_percent != null) {
      total += row.readiness_percent;
      count++;
    }
  }
  if (count) summary.average = Math.round(total / count);
  return summary;
}

export function formatCellFact(comp) {
  if (comp.status === 'reached') {
    return comp.strength_bonus_points ? `+${comp.strength_bonus_points} б.` : '';
  }
  if (comp.status === 'missing') return 'Пробел';
  if (comp.mandatory_done < comp.mandatory_total) {
    return `${comp.mandatory_done}/${comp.mandatory_total} обяз.`;
  }
  if (comp.optional_points_earned < comp.min_optional_points) {
    return `${comp.optional_points_earned}/${comp.min_optional_points} б.`;
  }
  return `${comp.optional_done_count}/${comp.min_optional_count} доп.`;
}
