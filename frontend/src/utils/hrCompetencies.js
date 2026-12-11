export const GENDER_LABELS = {
  male: 'Мужской',
  female: 'Женский',
};

export const CRITERION_TYPE_LABELS = {
  moodle_course: 'Курс Moodle',
  project_task: 'Проектное задание',
  experience: 'Опыт / стажировка',
  document: 'Документ',
};

export const DOC_TYPE_LABELS = {
  diploma: 'Диплом',
  certificate: 'Сертификат',
  license: 'Допуск / лицензия',
  medical: 'Медосмотр / медкнижка',
  safety_permit: 'Удостоверение ОТ и ПБ',
  other: 'Другой документ',
};

export const DOC_STATUS_LABELS = {
  pending: 'На проверке',
  verified: 'Проверен',
  rejected: 'Отклонён',
  expired: 'Просрочен',
};

export const COMPETENCY_STATUS_LABELS = {
  reached: 'Подтверждена',
  in_progress: 'В процессе',
  missing: 'Пробел',
};

export const CRITERION_STATUS_LABELS = {
  not_started: 'Не начато',
  in_progress: 'В процессе',
  completed: 'Выполнено',
};

export const FORMAL_CHECK_STATUS_LABELS = {
  matched: 'Соответствует',
  mismatch: 'Расхождение',
  missing_data: 'Нет данных',
};

const VALID_CRITERION_TYPES = new Set(Object.keys(CRITERION_TYPE_LABELS));

export function pluralizeRu(count, one, few, many) {
  const abs = Math.abs(Number(count) || 0);
  const mod100 = abs % 100;
  const mod10 = abs % 10;
  if (mod100 >= 11 && mod100 <= 14) return many;
  if (mod10 === 1) return one;
  if (mod10 >= 2 && mod10 <= 4) return few;
  return many;
}

function formatMoney(value) {
  const num = Number(value);
  if (!Number.isFinite(num)) return '';
  return Math.round(num).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
}

export function formatSalaryRange(min, max) {
  const hasMin = min !== null && min !== undefined && min !== '' && Number.isFinite(Number(min));
  const hasMax = max !== null && max !== undefined && max !== '' && Number.isFinite(Number(max));
  if (!hasMin && !hasMax) return '—';
  if (hasMin && hasMax) {
    const a = Math.round(Number(min));
    const b = Math.round(Number(max));
    if (a === b) return `${formatMoney(a)} ₽`;
    return `${formatMoney(a)} – ${formatMoney(b)} ₽`;
  }
  if (hasMin) return `от ${formatMoney(min)} ₽`;
  return `до ${formatMoney(max)} ₽`;
}

export function formatExperienceYears(years) {
  if (years === null || years === undefined || years === '') return '—';
  const num = Number(years);
  if (!Number.isFinite(num) || num < 0) return '—';
  if (Number.isInteger(num)) return `${num} г.`;
  return `${num.toFixed(1).replace('.', ',')} г.`;
}

export function formatRoleRequirementsSummary(role) {
  if (!role) return '—';
  const parts = [];
  if (role.req_experience_years !== null && role.req_experience_years !== undefined && role.req_experience_years !== '') {
    parts.push(`Стаж ≥ ${formatExperienceYears(role.req_experience_years)}`);
  }
  const hasAgeMin = role.req_age_min !== null && role.req_age_min !== undefined && role.req_age_min !== '';
  const hasAgeMax = role.req_age_max !== null && role.req_age_max !== undefined && role.req_age_max !== '';
  if (hasAgeMin && hasAgeMax) {
    parts.push(`${role.req_age_min}–${role.req_age_max} лет`);
  } else if (hasAgeMin) {
    parts.push(`от ${role.req_age_min} лет`);
  } else if (hasAgeMax) {
    parts.push(`до ${role.req_age_max} лет`);
  }
  if (role.req_education && String(role.req_education).trim()) {
    parts.push(String(role.req_education).trim());
  }
  if (role.req_gender && GENDER_LABELS[role.req_gender]) {
    parts.push(GENDER_LABELS[role.req_gender]);
  }
  return parts.length ? parts.join(' · ') : '—';
}

export function formatCompetencyTitle(name, gradeLabel) {
  const cleanName = String(name || '').trim();
  const cleanGrade = String(gradeLabel || '').trim();
  if (!cleanGrade) return cleanName;
  return `${cleanName} · ${cleanGrade}`;
}

export function formatCriteriaBreakdown(input) {
  let byType = {};
  if (Array.isArray(input)) {
    for (const item of input) {
      const t = item?.criterion_type;
      if (t) byType[t] = (byType[t] || 0) + 1;
    }
  } else if (input?.criteria_by_type && typeof input.criteria_by_type === 'object') {
    byType = input.criteria_by_type;
  } else if (Array.isArray(input?.criteria)) {
    for (const item of input.criteria) {
      const t = item?.criterion_type;
      if (t) byType[t] = (byType[t] || 0) + 1;
    }
  }

  const order = [
    ['moodle_course', 'курс', 'курса', 'курсов'],
    ['project_task', 'задание', 'задания', 'заданий'],
    ['experience', 'опыт', 'опыта', 'опытов'],
    ['document', 'документ', 'документа', 'документов'],
  ];

  const parts = [];
  for (const [key, one, few, many] of order) {
    const count = Number(byType[key] || 0);
    if (count > 0) {
      if (key === 'experience') {
        parts.push(count === 1 ? '1 опыт' : `${count} стажировки`);
      } else {
        parts.push(`${count} ${pluralizeRu(count, one, few, many)}`);
      }
    }
  }
  return parts.length ? parts.join(' · ') : 'Нет условий';
}

export function formatCompetencyRuleSummary(comp) {
  if (!comp) return '—';
  const criteria = Array.isArray(comp.criteria) ? comp.criteria : [];
  const total = comp.criteria_count !== undefined ? Number(comp.criteria_count) : criteria.length;
  if (total === 0) return 'Нет условий';

  if (comp.rule_mode === 'all_required') {
    return `Все ${total} ${pluralizeRu(total, 'условие', 'условия', 'условий')}`;
  }

  const mandatoryCount = comp.mandatory_count !== undefined
    ? Number(comp.mandatory_count)
    : criteria.filter((c) => Boolean(c.is_mandatory)).length;
  const optionalCount = comp.optional_count !== undefined
    ? Number(comp.optional_count)
    : criteria.filter((c) => !c.is_mandatory).length;
  const optionalPointsSum = comp.optional_points_sum !== undefined
    ? Number(comp.optional_points_sum)
    : criteria.filter((c) => !c.is_mandatory).reduce((sum, c) => sum + (Number(c.points) || 0), 0);
  const minPoints = Number(comp.min_optional_points || 0);
  const minCount = Number(comp.min_optional_count || 0);

  const parts = [];
  if (mandatoryCount > 0) {
    parts.push(`${mandatoryCount} обяз.`);
  }
  if (minPoints > 0) {
    parts.push(`≥ ${minPoints} из ${optionalPointsSum} б.`);
  } else if (minCount > 0) {
    parts.push(`≥ ${minCount} из ${optionalCount} доп.`);
  } else if (optionalCount > 0) {
    parts.push(`${optionalCount} доп. (${optionalPointsSum} б.)`);
  }
  return parts.length ? parts.join(' + ') : `Все ${total} ${pluralizeRu(total, 'условие', 'условия', 'условий')}`;
}

export function calculateAgeFromIso(birthDateStr, today = new Date()) {
  if (!birthDateStr || typeof birthDateStr !== 'string') return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(birthDateStr.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (!year || month < 1 || month > 12 || day < 1 || day > 31) return null;
  let age = today.getFullYear() - year;
  const currentMonth = today.getMonth() + 1;
  const currentDay = today.getDate();
  if (currentMonth < month || (currentMonth === month && currentDay < day)) {
    age -= 1;
  }
  return age >= 0 ? age : null;
}

export function formatDateRu(isoValue) {
  if (!isoValue || typeof isoValue !== 'string') return '—';
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(isoValue.trim());
  if (!match) return isoValue;
  return `${match[3]}.${match[2]}.${match[1]}`;
}

export function getInitials(firstName, lastName, fallback = '') {
  const letters = [firstName, lastName]
    .map((v) => String(v || '').trim())
    .filter(Boolean)
    .map((v) => v[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();
  if (letters) return letters;
  const cleanFallback = String(fallback || '').trim();
  return cleanFallback ? cleanFallback.slice(0, 2).toUpperCase() : 'С';
}

export function validateCompetencyForm(form) {
  const fieldErrors = {};
  const criteriaErrors = {};
  const criteria = Array.isArray(form?.criteria) ? form.criteria : [];

  if (!String(form?.name || '').trim()) {
    fieldErrors.name = 'Укажите название компетенции';
  }
  if (criteria.length === 0) {
    fieldErrors.criteria = 'Добавьте хотя бы одно условие подтверждения';
  }

  const ruleMode = form?.rule_mode === 'mandatory_and_points' ? 'mandatory_and_points' : 'all_required';
  let mandatoryCount = 0;
  let optionalCount = 0;
  let optionalPointsSum = 0;

  criteria.forEach((item, index) => {
    const key = item._key ?? index;
    const err = {};
    if (!VALID_CRITERION_TYPES.has(item.criterion_type)) {
      err.criterion_type = 'Некорректный тип условия';
    }
    if (!String(item.title || '').trim()) {
      err.title = 'Укажите название условия';
    }
    const isMandatory = ruleMode === 'all_required' ? true : Boolean(item.is_mandatory);
    const pts = Number(item.points ?? 0);
    if (!isMandatory && (!Number.isFinite(pts) || pts < 0 || !Number.isInteger(pts))) {
      err.points = 'Баллы должны быть целым числом ≥ 0';
    }
    if (item.required_months !== '' && item.required_months !== null && item.required_months !== undefined) {
      const m = Number(item.required_months);
      if (!Number.isFinite(m) || m < 1) {
        err.required_months = 'Укажите срок ≥ 1 мес.';
      }
    }
    if (item.target_duration_days !== '' && item.target_duration_days !== null && item.target_duration_days !== undefined) {
      const d = Number(item.target_duration_days);
      if (!Number.isFinite(d) || d < 1) {
        err.target_duration_days = 'Укажите срок ≥ 1 дн.';
      }
    }
    if (Object.keys(err).length > 0) {
      criteriaErrors[key] = err;
    }

    if (isMandatory) {
      mandatoryCount += 1;
    } else {
      optionalCount += 1;
      optionalPointsSum += Number.isFinite(pts) && pts > 0 ? pts : 0;
    }
  });

  if (ruleMode === 'mandatory_and_points') {
    const minPoints = Number(form?.min_optional_points ?? 0);
    const minCount = Number(form?.min_optional_count ?? 0);

    if (!Number.isFinite(minPoints) || minPoints < 0) {
      fieldErrors.min_optional_points = 'Порог баллов не может быть отрицательным';
    } else if (minPoints > optionalPointsSum) {
      fieldErrors.min_optional_points = `Порог баллов (${minPoints}) превышает сумму доп. условий (${optionalPointsSum} б.)`;
    }

    if (!Number.isFinite(minCount) || minCount < 0) {
      fieldErrors.min_optional_count = 'Минимум условий не может быть отрицательным';
    } else if (minCount > optionalCount) {
      fieldErrors.min_optional_count = `Минимум условий (${minCount}) больше числа доп. условий (${optionalCount})`;
    }
  }

  const valid = Object.keys(fieldErrors).length === 0 && Object.keys(criteriaErrors).length === 0;
  return {
    valid,
    fieldErrors,
    criteriaErrors,
    stats: {
      totalCount: criteria.length,
      mandatoryCount,
      optionalCount,
      optionalPointsSum,
    },
  };
}

export function validateStaffingRoleForm(form) {
  const fieldErrors = {};
  if (!String(form?.title || '').trim()) {
    fieldErrors.title = 'Укажите название должности';
  }
  const headcount = Number(form?.headcount);
  if (!Number.isInteger(headcount) || headcount < 1) {
    fieldErrors.headcount = 'Количество ставок должно быть не меньше 1';
  }

  const hasSalMin = form?.salary_min !== '' && form?.salary_min !== null && form?.salary_min !== undefined;
  const hasSalMax = form?.salary_max !== '' && form?.salary_max !== null && form?.salary_max !== undefined;
  if (hasSalMin && Number(form.salary_min) < 0) {
    fieldErrors.salary_min = 'Зарплата не может быть отрицательной';
  }
  if (hasSalMax && Number(form.salary_max) < 0) {
    fieldErrors.salary_max = 'Зарплата не может быть отрицательной';
  }
  if (hasSalMin && hasSalMax && Number(form.salary_max) < Number(form.salary_min)) {
    fieldErrors.salary_max = 'Максимальная зарплата меньше минимальной';
  }

  const hasAgeMin = form?.req_age_min !== '' && form?.req_age_min !== null && form?.req_age_min !== undefined;
  const hasAgeMax = form?.req_age_max !== '' && form?.req_age_max !== null && form?.req_age_max !== undefined;
  if (hasAgeMin && (Number(form.req_age_min) < 14 || Number(form.req_age_min) > 100)) {
    fieldErrors.req_age_min = 'Укажите возраст от 14 до 100';
  }
  if (hasAgeMax && (Number(form.req_age_max) < 14 || Number(form.req_age_max) > 100)) {
    fieldErrors.req_age_max = 'Укажите возраст от 14 до 100';
  }
  if (hasAgeMin && hasAgeMax && Number(form.req_age_max) < Number(form.req_age_min)) {
    fieldErrors.req_age_max = 'Максимальный возраст меньше минимального';
  }

  const hasExp = form?.req_experience_years !== '' && form?.req_experience_years !== null && form?.req_experience_years !== undefined;
  if (hasExp && Number(form.req_experience_years) < 0) {
    fieldErrors.req_experience_years = 'Стаж не может быть отрицательным';
  }

  return {
    valid: Object.keys(fieldErrors).length === 0,
    fieldErrors,
  };
}
