import React from 'react';
import styles from '../../styles/HrWorkspace.module.css';

/**
 * 100% stacked horizontal progress bar with percentage on the right,
 * centered concise legend underneath, and custom hover tooltip per segment.
 */
export default function ProfileReadinessChart({
  title,
  percent = null,
  segments = [],
  action = null,
}) {
  const total = segments.reduce((sum, seg) => sum + Math.max(0, Number(seg.count) || 0), 0);
  const activeSegments = segments.filter((seg) => (Number(seg.count) || 0) > 0);

  return (
    <div className={styles.readinessChartBlock}>
      <div className={styles.readinessChartHead}>
        <h3 className={styles.readinessChartTitle}>{title}</h3>
        {action}
      </div>

      <div className={styles.readinessChartRow}>
        <div
          className={styles.stackedBarTrack}
          role="img"
          aria-label={
            total > 0
              ? `${title}: ${percent ?? 0}% (${segments.map((s) => `${s.label}: ${s.count}`).join(', ')})`
              : `${title}: нет данных`
          }
        >
          {total === 0 ? (
            <div className={`${styles.batterySegEmpty} ${styles.stackedBarEmpty}`} />
          ) : (
            activeSegments.map((seg, idx) => {
              const count = Number(seg.count) || 0;
              const widthPct = (count / total) * 100;
              const displayPct = Math.round(widthPct);
              const isFirst = idx === 0;
              const isLast = idx === activeSegments.length - 1;
              const radiusStyle =
                isFirst && isLast
                  ? '6px'
                  : isFirst
                    ? '6px 0 0 6px'
                    : isLast
                      ? '0 6px 6px 0'
                      : '0';

              const tooltipAlignClass =
                isFirst && !isLast && widthPct < 30
                  ? styles.stackedBarTooltipLeft
                  : isLast && !isFirst && widthPct < 30
                    ? styles.stackedBarTooltipRight
                    : '';

              return (
                <div
                  key={seg.key}
                  className={styles.stackedBarSegment}
                  style={{
                    width: `${widthPct}%`,
                    background: seg.color,
                    borderRadius: radiusStyle,
                  }}
                  tabIndex={0}
                >
                  <div
                    className={`${styles.stackedBarTooltip} ${tooltipAlignClass}`}
                    role="tooltip"
                  >
                    <span
                      className={styles.stackedBarTooltipDot}
                      style={{ background: seg.color }}
                      aria-hidden="true"
                    />
                    <span className={styles.stackedBarTooltipLabel}>{seg.label}:</span>
                    <strong>{displayPct}%</strong>
                    <span className={styles.stackedBarTooltipCount}>({count})</span>
                  </div>
                </div>
              );
            })
          )}
        </div>

        <span className={styles.stackedBarPercent}>
          {percent !== null && total > 0 ? `${percent}%` : '—'}
        </span>
      </div>

      {total > 0 && (
        <div className={styles.stackedBarLegend}>
          {segments.map((seg) => (
            <span key={seg.key} className={styles.stackedBarLegendItem}>
              <span
                className={styles.stackedBarLegendDot}
                style={{ background: seg.color }}
                aria-hidden="true"
              />
              <span>{seg.label}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
