export interface MetricsSnapshot {
  timestamp: string;
  period: string;
  efficiency: EfficiencyMetrics;
  quality: QualityMetrics;
  collaboration: CollaborationMetrics;
  adoption: AdoptionMetrics;
}

export interface EfficiencyMetrics {
  requirement_to_code_hours: number;
  code_adoption_rate: number;
  test_auto_gen_rate: number;
  human_review_rounds: number;
  async_handoff_wait_hours: number;
}

export interface QualityMetrics {
  ai_code_bug_rate: number;
  test_coverage: number;
  review_issue_detection_rate: number;
  conflict_resolution_rate: number;
}

export interface CollaborationMetrics {
  cross_region_task_completion_rate: number;
  handoff_completeness_rate: number;
  agent_concurrent_capacity: number;
}

export interface AdoptionMetrics {
  agent_usage_rate: number;
  uds_doc_coverage: number;
  workflow_automation_rate: number;
}

export interface Alert {
  id: string;
  rule_id: string;
  rule_name: string;
  severity: 'info' | 'warning' | 'critical';
  status: 'active' | 'acknowledged' | 'resolved';
  message: string;
  metric_path: string;
  metric_value: number;
  threshold: number;
  timestamp: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  region: string;
}

export interface AlertRule {
  id: string;
  name: string;
  metric_path: string;
  operator: string;
  threshold: number;
  severity: string;
  category: string;
  description: string;
  enabled: boolean;
}

export interface HealthStatus {
  status: string;
  components: ComponentHealth[];
  timestamp: string;
}

export interface ComponentHealth {
  component: string;
  healthy: boolean;
  message: string;
  timestamp: string;
  details: Record<string, unknown>;
}

export interface TrendPoint {
  timestamp: string;
  value: number | null;
}

export interface EventCounts {
  [eventType: string]: number;
}
