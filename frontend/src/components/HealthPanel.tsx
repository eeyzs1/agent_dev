import type { ComponentHealth } from '../api/types';

interface HealthPanelProps {
  components: ComponentHealth[];
}

export function HealthPanel({ components }: HealthPanelProps) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 12 }}>
      {components.map((comp) => (
        <div
          key={comp.component}
          style={{
            border: '1px solid #e5e7eb',
            borderRadius: 8,
            padding: 12,
            borderLeft: `4px solid ${comp.healthy ? '#22c55e' : '#ef4444'}`,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
            <span style={{ fontSize: 13, fontWeight: 600, color: '#1f2937' }}>{comp.component}</span>
            <span
              style={{
                fontSize: 11,
                padding: '2px 6px',
                borderRadius: 4,
                backgroundColor: comp.healthy ? '#dcfce7' : '#fee2e2',
                color: comp.healthy ? '#16a34a' : '#dc2626',
              }}
            >
              {comp.healthy ? '✓ 健康' : '✗ 异常'}
            </span>
          </div>
          <div style={{ fontSize: 12, color: '#6b7280' }}>{comp.message}</div>
        </div>
      ))}
    </div>
  );
}
