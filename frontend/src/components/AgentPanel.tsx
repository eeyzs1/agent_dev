import { useState, useEffect, useCallback } from 'react';
import { fetchLLMStatus, fetchAgentTypes, runAgent, runPipeline } from '../api/client';
import type { LLMStatus, AgentType, AgentRunResult, PipelineRunResult } from '../api/client';

const CARD: React.CSSProperties = {
  border: '1px solid #e5e7eb', borderRadius: 8, padding: 16, marginBottom: 16, backgroundColor: '#fff',
};

const BADGE = (color: string): React.CSSProperties => ({
  display: 'inline-block', padding: '2px 8px', borderRadius: 4, fontSize: 11, fontWeight: 600, color: '#fff', backgroundColor: color,
});

const BTN: React.CSSProperties = {
  padding: '8px 16px', borderRadius: 6, border: 'none', fontSize: 13, fontWeight: 600, cursor: 'pointer',
};

const PIPELINE_OPTIONS = [
  { value: 'full', label: '完整流水线 (分析→代码→测试→审查)' },
  { value: 'code_gen', label: '代码生成 (分析→代码→测试)' },
  { value: 'requirement', label: '需求分析 (仅分析)' },
];

export function AgentPanel() {
  const [llmStatus, setLLMStatus] = useState<LLMStatus | null>(null);
  const [agentTypes, setAgentTypes] = useState<AgentType[]>([]);
  const [selectedAgent, setSelectedAgent] = useState('');
  const [selectedPipeline, setSelectedPipeline] = useState('full');
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<AgentRunResult | PipelineRunResult | null>(null);
  const [error, setError] = useState('');
  const [activeTab, setActiveTab] = useState<'pipeline' | 'agent'>('pipeline');

  useEffect(() => {
    fetchLLMStatus().then(setLLMStatus).catch(() => {});
    fetchAgentTypes().then(setAgentTypes).catch(() => {});
    const timer = setInterval(() => fetchLLMStatus().then(setLLMStatus).catch(() => {}), 15000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (agentTypes.length && !selectedAgent) {
      const first = agentTypes.find(a => a.type !== 'orchestrator');
      setSelectedAgent(first?.type || agentTypes[0]?.type || '');
    }
  }, [agentTypes, selectedAgent]);

  const samplePRD = {
    document_type: 'PRD',
    metadata: { id: 'PRD-demo-001', title: 'Demo需求', author: 'dashboard' },
    requirements: [{ id: 'REQ-1', title: '示例功能', description: '一个用于演示的示例功能需求' }],
  };

  const handleRunPipeline = useCallback(async () => {
    setRunning(true);
    setError('');
    setResult(null);
    try {
      const r = await runPipeline({ ...samplePRD, pipeline: selectedPipeline });
      setResult(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Pipeline运行失败');
    } finally {
      setRunning(false);
    }
  }, [selectedPipeline]);

  const handleRunAgent = useCallback(async () => {
    setRunning(true);
    setError('');
    setResult(null);
    try {
      const r = await runAgent(selectedAgent, samplePRD);
      setResult(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Agent运行失败');
    } finally {
      setRunning(false);
    }
  }, [selectedAgent]);

  const isPipelineResult = (r: any): r is PipelineRunResult => r && 'output' in r && typeof r.output === 'object' && 'steps' in (r.output || {});

  return (
    <div>
      <div style={CARD}>
        <h3 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 12px 0' }}>LLM 状态</h3>
        {llmStatus && (
          <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 13 }}>
            <span>供应商: <strong>{llmStatus.provider || '未配置'}</strong></span>
            <span>模型: <strong>{llmStatus.model || '默认'}</strong></span>
            <span>状态: <span style={BADGE(llmStatus.available ? '#22c55e' : '#ef4444')}>{llmStatus.available ? 'LLM就绪' : '规则回退'}</span></span>
            <span>调用: {llmStatus.call_count}次</span>
            <span>Token: {llmStatus.total_input_tokens + llmStatus.total_output_tokens}</span>
          </div>
        )}
      </div>

      <div style={{ display: 'flex', gap: 4, marginBottom: 12 }}>
        <button
          onClick={() => setActiveTab('pipeline')}
          style={{ ...BTN, backgroundColor: activeTab === 'pipeline' ? '#3b82f6' : '#e5e7eb', color: activeTab === 'pipeline' ? '#fff' : '#374151' }}
        >
          Pipeline（推荐）
        </button>
        <button
          onClick={() => setActiveTab('agent')}
          style={{ ...BTN, backgroundColor: activeTab === 'agent' ? '#3b82f6' : '#e5e7eb', color: activeTab === 'agent' ? '#fff' : '#374151' }}
        >
          单Agent
        </button>
      </div>

      {activeTab === 'pipeline' && (
        <div style={CARD}>
          <h3 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 12px 0' }}>运行 Pipeline</h3>
          <p style={{ fontSize: 12, color: '#6b7280', margin: '0 0 8px 0' }}>Orchestrator自动规划步骤，UDS文档在工具间自然流动</p>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <select value={selectedPipeline} onChange={(e) => setSelectedPipeline(e.target.value)} style={{ padding: '6px 12px', borderRadius: 4, border: '1px solid #d1d5db', fontSize: 13 }}>
              {PIPELINE_OPTIONS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
            </select>
            <button onClick={handleRunPipeline} disabled={running} style={{ ...BTN, backgroundColor: '#3b82f6', color: '#fff', opacity: running ? 0.6 : 1 }}>
              {running ? '运行中...' : '运行 Pipeline'}
            </button>
          </div>
        </div>
      )}

      {activeTab === 'agent' && (
        <div style={CARD}>
          <h3 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 12px 0' }}>运行单Agent</h3>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <select value={selectedAgent} onChange={(e) => setSelectedAgent(e.target.value)} style={{ padding: '6px 12px', borderRadius: 4, border: '1px solid #d1d5db', fontSize: 13 }}>
              {agentTypes.filter(a => a.type !== 'orchestrator').map((a) => <option key={a.type} value={a.type}>{a.description} ({a.type})</option>)}
            </select>
            <button onClick={handleRunAgent} disabled={running} style={{ ...BTN, backgroundColor: '#8b5cf6', color: '#fff', opacity: running ? 0.6 : 1 }}>
              {running ? '运行中...' : '运行'}
            </button>
          </div>
        </div>
      )}

      {error && <div style={{ padding: 12, backgroundColor: '#fee2e2', borderRadius: 6, color: '#dc2626', marginBottom: 16, fontSize: 13 }}>{error}</div>}

      {result && isPipelineResult(result) && (
        <div style={CARD}>
          <h3 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 12px 0' }}>
            Pipeline 结果 <span style={BADGE(result.llm_used ? '#22c55e' : '#f59e0b')}>{result.llm_used ? 'LLM' : '规则'}</span>
            <span style={{ fontSize: 12, color: '#6b7280', marginLeft: 8 }}>{result.duration_seconds?.toFixed(2)}s</span>
          </h3>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {result.output?.steps?.map((step, i) => (
              <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 13, padding: '4px 8px', backgroundColor: step.status === 'completed' ? '#f0fdf4' : '#fef2f2', borderRadius: 4 }}>
                <span>{step.status === 'completed' ? '✓' : '✗'}</span>
                <strong>{step.tool}</strong>
                <span style={BADGE(step.llm_used ? '#22c55e' : '#94a3b8')}>{step.llm_used ? 'LLM' : '规则'}</span>
                <span style={{ color: '#6b7280' }}>{step.duration_seconds?.toFixed(3)}s</span>
              </div>
            ))}
          </div>
          {result.output?.summary && (
            <pre style={{ fontSize: 11, backgroundColor: '#f9fafb', padding: 8, borderRadius: 4, marginTop: 8, whiteSpace: 'pre-wrap' }}>{result.output.summary}</pre>
          )}
        </div>
      )}

      {result && !isPipelineResult(result) && (
        <div style={CARD}>
          <h3 style={{ fontSize: 15, fontWeight: 600, margin: '0 0 12px 0' }}>Agent 结果</h3>
          <pre style={{ fontSize: 12, backgroundColor: '#f9fafb', padding: 12, borderRadius: 6, overflow: 'auto', maxHeight: 400 }}>
            {JSON.stringify(result, null, 2)}
          </pre>
        </div>
      )}
    </div>
  );
}
