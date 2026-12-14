import React from 'react';
import styles from '../styles/TaskComplexity.module.css';

const numberFormatter = new Intl.NumberFormat('ru-RU');
const percentFormatter = new Intl.NumberFormat('ru-RU', { style: 'percent' });
const criteria = [
  { key: 'effort', label: 'Трудозатраты', feature: 'active_minutes', unit: ' мин' },
  { key: 'stages', label: 'Сложность по этапам', feature: 'stage_count' },
  { key: 'novelty', label: 'Новизна для исполнителя' },
  { key: 'dependencies', label: 'Внешние зависимости', feature: 'dependency_count' },
  { key: 'risk', label: 'Последствия ошибки' },
];

export default function TaskComplexity({ analysis }) {
  if (!analysis?.breakdown || !analysis.features) return null;

  return (
    <div className={styles.analysis}>
      {analysis.explanation && <p>{analysis.explanation}</p>}
      <details open>
        <summary>Расчёт сложности · {numberFormatter.format(analysis.estimated_points)} из 100</summary>
        <ul className={styles.criteria}>
          {criteria.map(({ key, label, feature, unit = '' }) => (
            <li key={key}>
              <span>{label}{feature && ` (${numberFormatter.format(analysis.features[feature])}${unit})`}</span>
              <strong>{analysis.breakdown[key]} из 20</strong>
            </li>
          ))}
        </ul>
        {Number.isFinite(analysis.confidence) && (
          <p>Уверенность модели – {percentFormatter.format(analysis.confidence)}</p>
        )}
      </details>
    </div>
  );
}
