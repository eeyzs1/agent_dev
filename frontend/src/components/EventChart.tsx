import type { EventCounts } from '../api/types';

interface EventChartProps {
  counts: EventCounts;
}

const EVENT_LABELS: Record<string, string> = {
  agent_task_started: 'Agent启动',
  agent_task_completed: 'Agent完成',
  agent_task_failed: 'Agent失败',
  code_generated: '代码生成',
  code_accepted: '代码采纳',
  code_reviewed: '代码审查',
  test_generated: '测试生成',
  test_passed: '测试通过',
  test_failed: '测试失败',
  handoff_initiated: '交接发起',
  handoff_accepted: '交接接受',
  conflict_detected: '冲突检测',
  conflict_resolved: '冲突解决',
  workflow_started: '工作流启动',
  workflow_completed: '工作流完成',
  document_created: '文档创建',
  document_updated: '文档更新',
  review_issue_found: '审查问题',
  bug_reported: 'Bug报告',
  coverage_measured: '覆盖率测量',
};

export function EventChart({ counts }: EventChartProps) {
  const entries = Object.entries(counts).sort(([, a], [, b]) => b - a);
  const maxCount = Math.max(...Object.values(counts), 1);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      {entries.map(([eventType, count]) => {
        const pct = (count / maxCount) * 100;
        const label = EVENT_LABELS[eventType] || eventType;
        return (
          <div key={eventType} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{ fontSize: 12, color: '#4b5563', minWidth: 100, textAlign: 'right' }}>
              {label}
            </span>
            <div style={{ flex: 1, height: 20, backgroundColor: '#f3f4f6', borderRadius: 4, overflow: 'hidden' }}>
              <div
                style={{
                  height: '100%',
                  width: `${pct}%`,
                  backgroundColor: '#3b82f6',
                  borderRadius: 4,
                  minWidth: count > 0 ? 2 : 0,
                }}
              />
            </div>
            <span style={{ fontSize: 12, color: '#6b7280', minWidth: 40 }}>{count}</span>
          </div>
        );
      })}
      {entries.length === 0 && (
        <div style={{ padding: 16, textAlign: 'center', color: '#9ca3af', fontSize: 13 }}>
          暂无事件数据
        </div>
      )}
    </div>
  );
}
