import type { EfficiencyMetrics, QualityMetrics, CollaborationMetrics, AdoptionMetrics } from '../api/types';

interface MetricCardProps {
  title: string;
  value: string | number;
  unit?: string;
  target?: string;
  status?: 'good' | 'warning' | 'critical';
}

export function MetricCard({ title, value, unit, target, status }: MetricCardProps) {
  const statusColor =
    status === 'good' ? '#22c55e' : status === 'warning' ? '#f59e0b' : status === 'critical' ? '#ef4444' : '#6b7280';

  return (
    <div style={{ border: '1px solid #e5e7eb', borderRadius: 8, padding: 16, minWidth: 180 }}>
      <div style={{ fontSize: 12, color: '#6b7280', marginBottom: 4 }}>{title}</div>
      <div style={{ fontSize: 24, fontWeight: 700, color: statusColor }}>
        {typeof value === 'number' ? (value < 1 && value > 0 ? `${(value * 100).toFixed(1)}%` : value.toFixed(2)) : value}
        {unit && <span style={{ fontSize: 14, fontWeight: 400, marginLeft: 4 }}>{unit}</span>}
      </div>
      {target && <div style={{ fontSize: 11, color: '#9ca3af', marginTop: 4 }}>目标: {target}</div>}
    </div>
  );
}

interface MetricsPanelProps {
  efficiency: EfficiencyMetrics;
  quality: QualityMetrics;
  collaboration: CollaborationMetrics;
  adoption: AdoptionMetrics;
}

function rateStatus(rate: number, goodThreshold: number, warnThreshold: number): 'good' | 'warning' | 'critical' {
  if (rate >= goodThreshold) return 'good';
  if (rate >= warnThreshold) return 'warning';
  return 'critical';
}

export function EfficiencyPanel({ efficiency }: { efficiency: EfficiencyMetrics }) {
  return (
    <div>
      <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>效率指标</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 12 }}>
        <MetricCard title="需求到代码时间" value={efficiency.requirement_to_code_hours} unit="小时" target="≤ 8h" status={efficiency.requirement_to_code_hours <= 8 ? 'good' : efficiency.requirement_to_code_hours <= 16 ? 'warning' : 'critical'} />
        <MetricCard title="代码生成采纳率" value={efficiency.code_adoption_rate} target="≥ 60%" status={rateStatus(efficiency.code_adoption_rate, 0.6, 0.4)} />
        <MetricCard title="测试自动生成率" value={efficiency.test_auto_gen_rate} target="≥ 70%" status={rateStatus(efficiency.test_auto_gen_rate, 0.7, 0.5)} />
        <MetricCard title="人工审查轮次" value={efficiency.human_review_rounds} target="≤ 2" status={efficiency.human_review_rounds <= 2 ? 'good' : efficiency.human_review_rounds <= 3 ? 'warning' : 'critical'} />
        <MetricCard title="异步交接等待" value={efficiency.async_handoff_wait_hours} unit="小时" target="< 4h" status={efficiency.async_handoff_wait_hours <= 4 ? 'good' : efficiency.async_handoff_wait_hours <= 8 ? 'warning' : 'critical'} />
      </div>
    </div>
  );
}

export function QualityPanel({ quality }: { quality: QualityMetrics }) {
  return (
    <div>
      <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>质量指标</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 12 }}>
        <MetricCard title="AI代码Bug率" value={quality.ai_code_bug_rate} unit="/千行" target="≤ 5" status={quality.ai_code_bug_rate <= 5 ? 'good' : quality.ai_code_bug_rate <= 10 ? 'warning' : 'critical'} />
        <MetricCard title="测试覆盖率" value={quality.test_coverage} target="≥ 80%" status={rateStatus(quality.test_coverage, 0.8, 0.6)} />
        <MetricCard title="审查问题发现率" value={quality.review_issue_detection_rate} target="≥ 50%" status={rateStatus(quality.review_issue_detection_rate, 0.5, 0.3)} />
        <MetricCard title="冲突解决成功率" value={quality.conflict_resolution_rate} target="≥ 80%" status={rateStatus(quality.conflict_resolution_rate, 0.8, 0.6)} />
      </div>
    </div>
  );
}

export function CollaborationPanel({ collaboration }: { collaboration: CollaborationMetrics }) {
  return (
    <div>
      <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>协作指标</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 12 }}>
        <MetricCard title="跨区域任务完成率" value={collaboration.cross_region_task_completion_rate} target="≥ 95%" status={rateStatus(collaboration.cross_region_task_completion_rate, 0.95, 0.85)} />
        <MetricCard title="交接完整率" value={collaboration.handoff_completeness_rate} target="≥ 90%" status={rateStatus(collaboration.handoff_completeness_rate, 0.9, 0.75)} />
        <MetricCard title="Agent并发能力" value={collaboration.agent_concurrent_capacity} unit="任务" target="≥ 50" status={collaboration.agent_concurrent_capacity >= 50 ? 'good' : collaboration.agent_concurrent_capacity >= 20 ? 'warning' : 'critical'} />
      </div>
    </div>
  );
}

export function AdoptionPanel({ adoption }: { adoption: AdoptionMetrics }) {
  return (
    <div>
      <h3 style={{ fontSize: 16, fontWeight: 600, marginBottom: 12, color: '#1f2937' }}>采纳指标</h3>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 12 }}>
        <MetricCard title="Agent使用率" value={adoption.agent_usage_rate} target="≥ 80%" status={rateStatus(adoption.agent_usage_rate, 0.8, 0.6)} />
        <MetricCard title="UDS文档覆盖率" value={adoption.uds_doc_coverage} target="≥ 90%" status={rateStatus(adoption.uds_doc_coverage, 0.9, 0.75)} />
        <MetricCard title="工作流自动化率" value={adoption.workflow_automation_rate} target="≥ 60%" status={rateStatus(adoption.workflow_automation_rate, 0.6, 0.4)} />
      </div>
    </div>
  );
}

export function MetricsDashboard({ efficiency, quality, collaboration, adoption }: MetricsPanelProps) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 24 }}>
      <EfficiencyPanel efficiency={efficiency} />
      <QualityPanel quality={quality} />
      <CollaborationPanel collaboration={collaboration} />
      <AdoptionPanel adoption={adoption} />
    </div>
  );
}
