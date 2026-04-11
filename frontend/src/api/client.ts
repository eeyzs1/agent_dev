import type {
  MetricsSnapshot,
  Alert,
  AlertRule,
  HealthStatus,
  TrendPoint,
  EventCounts,
} from './types';

const API_BASE = '/api/v1';

async function fetchJSON<T>(url: string): Promise<T> {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`API error: ${res.status} ${res.statusText}`);
  }
  return res.json();
}

async function postJSON<T>(url: string): Promise<T> {
  const res = await fetch(url, { method: 'POST' });
  if (!res.ok) {
    throw new Error(`API error: ${res.status} ${res.statusText}`);
  }
  return res.json();
}

export async function fetchHealth(): Promise<HealthStatus> {
  return fetchJSON<HealthStatus>(`${API_BASE}/health`);
}

export async function fetchMetricsSnapshot(period: string = 'day'): Promise<MetricsSnapshot> {
  return fetchJSON<MetricsSnapshot>(`${API_BASE}/metrics/snapshot?period=${period}`);
}

export async function fetchMetricsTrend(
  metricPath: string,
  periods: number = 7,
  period: string = 'day',
): Promise<TrendPoint[]> {
  return fetchJSON<TrendPoint[]>(
    `${API_BASE}/metrics/trend?metric_path=${encodeURIComponent(metricPath)}&periods=${periods}&period=${period}`,
  );
}

export async function fetchEventCounts(): Promise<EventCounts> {
  return fetchJSON<EventCounts>(`${API_BASE}/metrics/event-counts`);
}

export async function fetchAlerts(
  status?: string,
  severity?: string,
  limit: number = 100,
): Promise<Alert[]> {
  const params = new URLSearchParams({ limit: String(limit) });
  if (status) params.set('status', status);
  if (severity) params.set('severity', severity);
  return fetchJSON<Alert[]>(`${API_BASE}/alerts?${params}`);
}

export async function fetchActiveAlerts(): Promise<Alert[]> {
  return fetchJSON<Alert[]>(`${API_BASE}/alerts/active`);
}

export async function fetchAlertSummary(): Promise<{ total_active: number; by_severity: Record<string, number> }> {
  return fetchJSON(`${API_BASE}/alerts/summary`);
}

export async function fetchAlertRules(): Promise<AlertRule[]> {
  return fetchJSON<AlertRule[]>(`${API_BASE}/alerts/rules`);
}

export async function acknowledgeAlert(alertId: string): Promise<void> {
  await postJSON(`${API_BASE}/alerts/${alertId}/acknowledge`);
}

export async function resolveAlert(alertId: string): Promise<void> {
  await postJSON(`${API_BASE}/alerts/${alertId}/resolve`);
}

export async function evaluateAlerts(): Promise<Alert[]> {
  return postJSON<Alert[]>(`${API_BASE}/alerts/evaluate`);
}
