import { useEffect, useState } from 'react';
import type { MetricsSnapshot, Alert, HealthStatus, EventCounts } from '../api/types';
import {
  fetchMetricsSnapshot,
  fetchActiveAlerts,
  fetchHealth,
  fetchEventCounts,
  fetchAlertSummary,
} from '../api/client';

export function useMetricsSnapshot(period: string = 'day', intervalMs: number = 30000) {
  const [snapshot, setSnapshot] = useState<MetricsSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await fetchMetricsSnapshot(period);
        if (mounted) {
          setSnapshot(data);
          setError(null);
        }
      } catch (e) {
        if (mounted) setError(e instanceof Error ? e.message : 'Failed to fetch metrics');
      } finally {
        if (mounted) setLoading(false);
      }
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [period, intervalMs]);

  return { snapshot, loading, error };
}

export function useActiveAlerts(intervalMs: number = 15000) {
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await fetchActiveAlerts();
        if (mounted) setAlerts(data);
      } catch {
        // ignore
      } finally {
        if (mounted) setLoading(false);
      }
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [intervalMs]);

  return { alerts, loading };
}

export function useHealth(intervalMs: number = 30000) {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await fetchHealth();
        if (mounted) setHealth(data);
      } catch {
        // ignore
      } finally {
        if (mounted) setLoading(false);
      }
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [intervalMs]);

  return { health, loading };
}

export function useEventCounts(intervalMs: number = 60000) {
  const [counts, setCounts] = useState<EventCounts>({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await fetchEventCounts();
        if (mounted) setCounts(data);
      } catch {
        // ignore
      } finally {
        if (mounted) setLoading(false);
      }
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [intervalMs]);

  return { counts, loading };
}

export function useAlertSummary(intervalMs: number = 30000) {
  const [summary, setSummary] = useState<{ total_active: number; by_severity: Record<string, number> }>({
    total_active: 0,
    by_severity: {},
  });

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await fetchAlertSummary();
        if (mounted) setSummary(data);
      } catch {
        // ignore
      }
    };
    load();
    const timer = setInterval(load, intervalMs);
    return () => {
      mounted = false;
      clearInterval(timer);
    };
  }, [intervalMs]);

  return summary;
}
