import type { Alert } from '../api/types';
import { acknowledgeAlert, resolveAlert } from '../api/client';

interface AlertPanelProps {
  alerts: Alert[];
  onRefresh?: () => void;
}

const severityColors: Record<string, string> = {
  critical: '#ef4444',
  warning: '#f59e0b',
  info: '#3b82f6',
};

const statusLabels: Record<string, string> = {
  active: '活跃',
  acknowledged: '已确认',
  resolved: '已解决',
};

export function AlertPanel({ alerts, onRefresh }: AlertPanelProps) {
  const handleAcknowledge = async (alertId: string) => {
    await acknowledgeAlert(alertId);
    onRefresh?.();
  };

  const handleResolve = async (alertId: string) => {
    await resolveAlert(alertId);
    onRefresh?.();
  };

  if (alerts.length === 0) {
    return (
      <div style={{ padding: 24, textAlign: 'center', color: '#6b7280' }}>
        ✅ 没有活跃告警
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {alerts.map((alert) => (
        <div
          key={alert.id}
          style={{
            border: '1px solid #e5e7eb',
            borderLeft: `4px solid ${severityColors[alert.severity] || '#6b7280'}`,
            borderRadius: 6,
            padding: 12,
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
          }}
        >
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
              <span
                style={{
                  fontSize: 11,
                  padding: '2px 8px',
                  borderRadius: 4,
                  backgroundColor: severityColors[alert.severity] || '#6b7280',
                  color: '#fff',
                  fontWeight: 600,
                }}
              >
                {alert.severity.toUpperCase()}
              </span>
              <span style={{ fontSize: 11, color: '#9ca3af' }}>
                {statusLabels[alert.status] || alert.status}
              </span>
            </div>
            <div style={{ fontSize: 14, fontWeight: 500, color: '#1f2937' }}>{alert.rule_name}</div>
            <div style={{ fontSize: 12, color: '#6b7280', marginTop: 2 }}>{alert.message}</div>
            <div style={{ fontSize: 11, color: '#9ca3af', marginTop: 4 }}>
              当前值: {alert.metric_value.toFixed(4)} | 阈值: {alert.threshold}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            {alert.status === 'active' && (
              <button
                onClick={() => handleAcknowledge(alert.id)}
                style={{
                  fontSize: 12,
                  padding: '4px 12px',
                  border: '1px solid #d1d5db',
                  borderRadius: 4,
                  background: '#fff',
                  cursor: 'pointer',
                }}
              >
                确认
              </button>
            )}
            {alert.status !== 'resolved' && (
              <button
                onClick={() => handleResolve(alert.id)}
                style={{
                  fontSize: 12,
                  padding: '4px 12px',
                  border: '1px solid #22c55e',
                  borderRadius: 4,
                  background: '#f0fdf4',
                  color: '#16a34a',
                  cursor: 'pointer',
                }}
              >
                解决
              </button>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

interface AlertSummaryBarProps {
  totalActive: number;
  bySeverity: Record<string, number>;
}

export function AlertSummaryBar({ totalActive, bySeverity }: AlertSummaryBarProps) {
  return (
    <div style={{ display: 'flex', gap: 16, alignItems: 'center', padding: '8px 0' }}>
      <span style={{ fontSize: 14, fontWeight: 600, color: '#1f2937' }}>
        活跃告警: {totalActive}
      </span>
      {Object.entries(bySeverity).map(([severity, count]) => (
        <span
          key={severity}
          style={{
            fontSize: 12,
            padding: '2px 8px',
            borderRadius: 4,
            backgroundColor: severityColors[severity] || '#6b7280',
            color: '#fff',
          }}
        >
          {severity}: {count}
        </span>
      ))}
    </div>
  );
}
