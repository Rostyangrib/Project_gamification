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
