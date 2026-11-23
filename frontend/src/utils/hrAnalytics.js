export function buildAnalyticsQuery(filters, timezone) {
  const query = new URLSearchParams();
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== '' && value != null) query.set(key, String(value));
  });
  query.set('timezone', timezone);
  return query.toString();
}

export function displayMetricValue(metric) {
  if (!metric || metric.data_status === 'insufficient' || metric.value == null) return null;
  return metric.value;
}

export function trendLabelIndexes(pointCount, plotWidth) {
  if (pointCount < 2) return pointCount === 1 ? [0] : [];

  const pointIntervals = pointCount - 1;
  const minimumLabelGap = 68; // Units of the SVG viewBox, like plotWidth.
  const pointsPerLabel = Math.max(1, Math.ceil(pointIntervals * minimumLabelGap / plotWidth));
  const labelIntervals = Math.max(1, Math.floor(pointIntervals / pointsPerLabel));
  return Array.from({ length: labelIntervals + 1 }, (_, index) =>
    Math.round(index * pointIntervals / labelIntervals),
  );
}
