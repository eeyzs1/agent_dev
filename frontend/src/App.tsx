import { useState } from 'react';
import { useMetricsSnapshot, useActiveAlerts, useHealth, useEventCounts, useAlertSummary } from './hooks/useData';
import { MetricsDashboard } from './components/MetricsPanel';
import { AlertPanel, AlertSummaryBar } from './components/AlertPanel';
import { HealthPanel } from './components/HealthPanel';
import { EventChart } from './components/EventChart';

type TabId = 'overview' | 'efficiency' | 'quality' | 'collaboration' | 'adoption' | 'alerts' | 'health';

const TABS: { id: TabId; label: string }[] = [
  { id: 'overview', label: '总览' },
  { id: 'efficiency', label: '效率' },
  { id: 'quality', label: '质量' },
  { id: 'collaboration', label: '协作' },
  { id: 'adoption', label: '采纳' },
  { id: 'alerts', label: '告警' },
  { id: 'health', label: '健康' },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabId>('overview');
  const [period, setPeriod] = useState('day');
  const { snapshot, loading, error } = useMetricsSnapshot(period);
  const { alerts, loading: alertsLoading } = useActiveAlerts();
  const { health } = useHealth();
  const { counts } = useEventCounts();
  const alertSummary = useAlertSummary();

  return (
    <div style={{ fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif', maxWidth: 1200, margin: '0 auto', padding: 24 }}>
      <header style={{ marginBottom: 24 }}>
        <h1 style={{ fontSize: 24, fontWeight: 700, color: '#111827', margin: 0 }}>
          AI 研发体系 Dashboard
        </h1>
        <p style={{ fontSize: 13, color: '#6b7280', marginTop: 4 }}>
          AI-Driven R&D System Metrics & Monitoring
        </p>
      </header>

      <AlertSummaryBar totalActive={alertSummary.total_active} bySeverity={alertSummary.by_severity} />

      <nav style={{ display: 'flex', gap: 4, borderBottom: '1px solid #e5e7eb', marginBottom: 20 }}>
        {TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setActiveTab(tab.id)}
            style={{
              padding: '8px 16px',
              fontSize: 13,
              border: 'none',
              borderBottom: activeTab === tab.id ? '2px solid #3b82f6' : '2px solid transparent',
              background: 'none',
              color: activeTab === tab.id ? '#3b82f6' : '#6b7280',
              fontWeight: activeTab === tab.id ? 600 : 400,
              cursor: 'pointer',
            }}
          >
            {tab.label}
          </button>
        ))}
        <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 8 }}>
          <select
            value={period}
            onChange={(e) => setPeriod(e.target.value)}
            style={{ fontSize: 12, padding: '4px 8px', border: '1px solid #d1d5db', borderRadius: 4 }}
          >
            <option value="hour">最近1小时</option>
            <option value="day">最近1天</option>
            <option value="week">最近1周</option>
            <option value="month">最近1月</option>
            <option value="quarter">最近1季度</option>
          </select>
        </div>
      </nav>

      {error && (
        <div style={{ padding: 12, backgroundColor: '#fee2e2', borderRadius: 6, color: '#dc2626', marginBottom: 16 }}>
          加载失败: {error}
        </div>
      )}

      {loading && !snapshot && (
        <div style={{ padding: 40, textAlign: 'center', color: '#9ca3af' }}>加载中...</div>
      )}

      {snapshot && (
        <>
          {activeTab === 'overview' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
              <MetricsDashboard
                efficiency={snapshot.efficiency}
                quality={snapshot.quality}
                collaboration={snapshot.collaboration}
                adoption={snapshot.adoption}
              />
              <div>
                <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>事件统计</h3>
                <EventChart counts={counts} />
              </div>
            </div>
          )}

          {activeTab === 'efficiency' && (
            <div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>效率指标</h3>
              <MetricsDashboard
                efficiency={snapshot.efficiency}
                quality={snapshot.quality}
                collaboration={snapshot.collaboration}
                adoption={snapshot.adoption}
              />
            </div>
          )}

          {activeTab === 'quality' && (
            <div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>质量指标</h3>
              <MetricsDashboard
                efficiency={snapshot.efficiency}
                quality={snapshot.quality}
                collaboration={snapshot.collaboration}
                adoption={snapshot.adoption}
              />
            </div>
          )}

          {activeTab === 'collaboration' && (
            <div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>协作指标</h3>
              <MetricsDashboard
                efficiency={snapshot.efficiency}
                quality={snapshot.quality}
                collaboration={snapshot.collaboration}
                adoption={snapshot.adoption}
              />
            </div>
          )}

          {activeTab === 'adoption' && (
            <div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>采纳指标</h3>
              <MetricsDashboard
                efficiency={snapshot.efficiency}
                quality={snapshot.quality}
                collaboration={snapshot.collaboration}
                adoption={snapshot.adoption}
              />
            </div>
          )}

          {activeTab === 'alerts' && (
            <div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>
                活跃告警 ({alerts.length})
              </h3>
              {alertsLoading ? (
                <div style={{ padding: 20, textAlign: 'center', color: '#9ca3af' }}>加载中...</div>
              ) : (
                <AlertPanel alerts={alerts} />
              )}
            </div>
          )}

          {activeTab === 'health' && health && (
            <div>
              <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>系统健康</h3>
              <HealthPanel components={health.components} />
            </div>
          )}
        </>
      )}
    </div>
  );
}
