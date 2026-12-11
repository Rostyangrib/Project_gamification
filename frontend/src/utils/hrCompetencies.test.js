import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateAgeFromIso,
  formatCompetencyRuleSummary,
  formatCompetencyTitle,
  formatCriteriaBreakdown,
  formatDateRu,
  formatExperienceYears,
  formatRoleRequirementsSummary,
  formatSalaryRange,
  getInitials,
  validateCompetencyForm,
  validateStaffingRoleForm,
} from './hrCompetencies.js';

test('formatSalaryRange formats min, max, equal, and empty ranges', () => {
  assert.equal(formatSalaryRange(75000, 95000), '75 000 – 95 000 ₽');
  assert.equal(formatSalaryRange(80000, 80000), '80 000 ₽');
  assert.equal(formatSalaryRange(75000, null), 'от 75 000 ₽');
  assert.equal(formatSalaryRange(null, 120000), 'до 120 000 ₽');
  assert.equal(formatSalaryRange(null, null), '—');
});

test('formatExperienceYears and formatRoleRequirementsSummary build compact strings', () => {
  assert.equal(formatExperienceYears(1), '1 г.');
  assert.equal(formatExperienceYears(2.5), '2,5 г.');
  assert.equal(formatExperienceYears(null), '—');

  assert.equal(
    formatRoleRequirementsSummary({
      req_experience_years: 1.5,
      req_age_min: 18,
      req_age_max: 55,
      req_education: 'СПО',
      req_gender: 'male',
    }),
    'Стаж ≥ 1,5 г. · 18–55 лет · СПО · Мужской',
  );
  assert.equal(formatRoleRequirementsSummary({}), '—');
});

test('formatCriteriaBreakdown and formatCompetencyRuleSummary render human-readable rules', () => {
  assert.equal(formatCompetencyTitle('Токарь', '3 разряд'), 'Токарь · 3 разряд');
  assert.equal(formatCompetencyTitle('Охрана труда', ''), 'Охрана труда');

  assert.equal(
    formatCriteriaBreakdown({
      criteria_by_type: { moodle_course: 2, project_task: 1, document: 1 },
    }),
    '2 курса · 1 задание · 1 документ',
  );
  assert.equal(formatCriteriaBreakdown([]), 'Нет условий');

  assert.equal(
    formatCompetencyRuleSummary({
      rule_mode: 'all_required',
      criteria_count: 4,
    }),
    'Все 4 условия',
  );
  assert.equal(
    formatCompetencyRuleSummary({
      rule_mode: 'mandatory_and_points',
      criteria_count: 5,
      mandatory_count: 2,
      optional_count: 3,
      optional_points_sum: 10,
      min_optional_points: 8,
      min_optional_count: 0,
    }),
    '2 обяз. + ≥ 8 из 10 б.',
  );
});

test('validateCompetencyForm blocks impossible point or count thresholds', () => {
  const invalid = validateCompetencyForm({
    name: 'Сварщик',
    rule_mode: 'mandatory_and_points',
    min_optional_points: 12,
    min_optional_count: 3,
    criteria: [
      { _key: 'a', criterion_type: 'moodle_course', title: 'Курс', is_mandatory: true, points: 0 },
      { _key: 'b', criterion_type: 'project_task', title: 'Задание 1', is_mandatory: false, points: 5 },
      { _key: 'c', criterion_type: 'experience', title: 'Стажировка', is_mandatory: false, points: 4 },
    ],
  });
  assert.equal(invalid.valid, false);
  assert.ok(invalid.fieldErrors.min_optional_points);
  assert.ok(invalid.fieldErrors.min_optional_count);
  assert.equal(invalid.stats.mandatoryCount, 1);
  assert.equal(invalid.stats.optionalCount, 2);
  assert.equal(invalid.stats.optionalPointsSum, 9);

  const valid = validateCompetencyForm({
    name: 'Сварщик',
    rule_mode: 'mandatory_and_points',
    min_optional_points: 8,
    min_optional_count: 1,
    criteria: [
      { _key: 'a', criterion_type: 'moodle_course', title: 'Курс', is_mandatory: true, points: 0 },
      { _key: 'b', criterion_type: 'project_task', title: 'Задание 1', is_mandatory: false, points: 5 },
      { _key: 'c', criterion_type: 'experience', title: 'Стажировка', is_mandatory: false, points: 4 },
    ],
  });
  assert.equal(valid.valid, true);
  assert.deepEqual(valid.fieldErrors, {});
  assert.deepEqual(valid.criteriaErrors, {});
});

test('validateStaffingRoleForm checks headcount, salary and age bounds', () => {
  const bad = validateStaffingRoleForm({
    title: '',
    headcount: 0,
    salary_min: 90000,
    salary_max: 70000,
    req_age_min: 40,
    req_age_max: 25,
    req_experience_years: -1,
  });
  assert.equal(bad.valid, false);
  assert.ok(bad.fieldErrors.title);
  assert.ok(bad.fieldErrors.headcount);
  assert.ok(bad.fieldErrors.salary_max);
  assert.ok(bad.fieldErrors.req_age_max);
  assert.ok(bad.fieldErrors.req_experience_years);

  const ok = validateStaffingRoleForm({
    title: 'Токарь',
    headcount: 3,
    salary_min: 75000,
    salary_max: 95000,
    req_age_min: 18,
    req_age_max: 55,
    req_experience_years: 1,
  });
  assert.equal(ok.valid, true);
});

test('date, age, and initials helpers behave accurately', () => {
  assert.equal(formatDateRu('2028-12-31'), '31.12.2028');
  assert.equal(formatDateRu(null), '—');
  assert.equal(calculateAgeFromIso('1995-06-15', new Date(2026, 5, 14)), 30);
  assert.equal(calculateAgeFromIso('1995-06-15', new Date(2026, 5, 15)), 31);
  assert.equal(getInitials('Иван', 'Петров'), 'ИП');
});
