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

async function postJSON<T>(url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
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

export interface LLMStatus {
  available: boolean;
  provider: string;
  model: string;
  call_count: number;
  error_count: number;
  total_input_tokens: number;
  total_output_tokens: number;
}

export interface AgentType {
  type: string;
  description: string;
}

export interface AgentRunResult {
  success: boolean;
  agent_id: string;
  agent_type: string;
  task_id: string;
  output: unknown;
  errors: string[];
  duration_seconds: number;
  llm_used: boolean;
  token_usage: Record<string, number>;
}

export interface WorkflowTemplate {
  id: string;
  name: string;
  description: string;
}

export interface WorkflowRunResult {
  execution_id: string;
  workflow_id: string;
  status: string;
  duration_seconds: number;
  error: string | null;
  step_results: Record<string, string>;
}

export async function fetchLLMStatus(): Promise<LLMStatus> {
  return fetchJSON<LLMStatus>(`${API_BASE}/llm/status`);
}

export async function configureLLM(provider: string, apiKey: string, model: string = ''): Promise<LLMStatus> {
  return postJSON<LLMStatus>(`${API_BASE}/llm/configure`, { provider, api_key: apiKey, model });
}

export async function fetchAgentTypes(): Promise<AgentType[]> {
  return fetchJSON<AgentType[]>(`${API_BASE}/agents/types`);
}

export async function runAgent(agentType: string, inputData: unknown, context?: Record<string, string>): Promise<AgentRunResult> {
  return postJSON<AgentRunResult>(`${API_BASE}/agents/run`, {
    agent_type: agentType,
    input_data: inputData,
    context: context || {},
  });
}

export interface PipelineStepResult {
  tool: string;
  output_key: string;
  status: string;
  duration_seconds: number;
  llm_used: boolean;
}

export interface PipelineRunResult {
  success: boolean;
  llm_used: boolean;
  duration_seconds: number;
  output: {
    request_id: string;
    status: string;
    steps: PipelineStepResult[];
    summary: string;
  };
  errors: string[];
}

export async function runPipeline(input: Record<string, unknown>): Promise<PipelineRunResult> {
  return postJSON<PipelineRunResult>(`${API_BASE}/pipeline/run`, input);
}

export async function fetchWorkflowTemplates(): Promise<WorkflowTemplate[]> {
  return fetchJSON<WorkflowTemplate[]>(`${API_BASE}/workflows/templates`);
}

export async function runWorkflow(workflowId: string, initialContext?: Record<string, unknown>): Promise<WorkflowRunResult> {
  return postJSON<WorkflowRunResult>(`${API_BASE}/workflows/run`, {
    workflow_id: workflowId,
    initial_context: initialContext,
  });
}
