import { useState } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import apiClient from '../../../api/client';
import { AgentUsageComparison, useAgentUsageReport } from '../AgentUsageComparison';

import type { DashboardWidget } from '../../../api/dashboards';
import { scopedDashboardWidgets } from '../agentDashboardScope';

function DashboardWithScopedCard() {
  const [agent, setAgent] = useState('');
  const [channel, setChannel] = useState('');
  const query = useAgentUsageReport('a', 'd', true);
  const result = query.data && scopedDashboardWidgets([{
    id: 'model', type: 'metric_card', title: 'Model Calls', grid: { x: 0, y: 0, w: 4, h: 2 }, config: {},
    data_source: { kind: 'declared_query', query_key: 'web_chat_metering_overview', field: 'model_calls' },
  } as DashboardWidget], query.data, agent, channel);
  return <>
    <AgentUsageComparison {...{ query, agent, channel, setAgent, setChannel }} />
    <output aria-label="Model Calls card">{String(result?.model.data.value ?? '')}</output>
  </>;
}

vi.mock('../../../api/client', () => ({ default: { get: vi.fn() } }));

it('filters channel and agent independently and distinguishes missing price from zero', async () => {
  const row = {
    input_tokens: 100, output_tokens: 20, model_calls: 1,
    token_covered_calls: 1, price_covered_calls: 0, estimated_cost_usd: null,
  };
  vi.mocked(apiClient.get).mockResolvedValue({ data: { rows: [
    { ...row, agent_name: 'Tris', profile_key: 'tris', channel: 'public_web_chat',
      public_visitors: 1, public_exchanges: 1, completed_staff_runs: null },
    { ...row, agent_name: 'Workspace Agent', profile_key: 'workspace', channel: 'signed_in_chat',
      public_visitors: null, public_exchanges: null, completed_staff_runs: 1,
      model_calls: 2, price_covered_calls: 2, estimated_cost_usd: '0' },
  ] } });
  const query = new QueryClient();
  render(<QueryClientProvider client={query}><DashboardWithScopedCard /></QueryClientProvider>);
  fireEvent.click(screen.getByRole('button', { name: 'Compare agents' }));
  expect(await screen.findByRole('rowheader', { name: 'Tris' })).toBeVisible();
  expect(screen.getByRole('rowheader', { name: 'Workspace Agent' })).toBeVisible();
  expect(screen.getByText('Not reported')).toBeVisible();
  expect(screen.getByLabelText('Model Calls card')).toHaveTextContent('3');
  expect(screen.getByText(/^0$/)).toBeVisible();
  fireEvent.change(screen.getByLabelText('Channel'), { target: { value: 'signed_in_chat' } });
  expect(screen.queryByRole('rowheader', { name: 'Tris' })).not.toBeInTheDocument();
  expect(screen.getByLabelText('Model Calls card')).toHaveTextContent('2');
  fireEvent.change(screen.getByLabelText('Agent'), { target: { value: 'tris' } });
  expect(screen.getByText('No measured activity for this selection.')).toBeVisible();
  expect(screen.getByLabelText('Model Calls card')).toHaveTextContent('0');
  fireEvent.change(screen.getByLabelText('Channel'), { target: { value: '' } });
  expect(screen.getByRole('rowheader', { name: 'Tris' })).toBeVisible();
});

it('updates the chart and usage summary together without carrying public visitors into signed-in chat', () => {
  const mk = (id: string, type: string, field: string, query_key = 'web_chat_metering_overview') =>
    ({ id, type, title: id, grid: { x: 0, y: 0, w: 4, h: 2 }, config: {}, data_source: { kind: 'declared_query', query_key, field } }) as DashboardWidget;
  const widgets = [mk('visitors', 'metric_card', 'users'), mk('exchanges', 'metric_card', 'interactions'),
    mk('input', 'chart_bar', 'input_tokens', 'web_chat_metering_models'), mk('cost', 'record_summary', '')];
  const usage = { model_calls: 1, token_covered_calls: 1, price_covered_calls: 1,
    input_tokens: 80, output_tokens: 20, estimated_cost_usd: '0' };
  const report = { from_utc: 'start', through_utc: 'end', rows: [
    { ...usage, profile_key: 'tris', agent_name: 'Tris', channel: 'public_web_chat' as const,
      public_visitors: 2, public_exchanges: 3, completed_staff_runs: null,
      models: [{ ...usage, provider: 'test', model: 'Tris model' }] },
    { ...usage, input_tokens: 200, estimated_cost_usd: null, profile_key: 'workspace',
      agent_name: 'Workspace Agent', channel: 'signed_in_chat' as const,
      public_visitors: null, public_exchanges: null, completed_staff_runs: 1,
      models: [{ ...usage, input_tokens: 200, estimated_cost_usd: null, provider: 'test', model: 'Staff model' }] },
  ] };
  const pub = scopedDashboardWidgets(widgets, report, 'tris', '');
  expect(pub.visitors.data.value).toBe(2);
  expect(pub.input.data.series).toMatchObject([{ label: 'Tris model', value: 80 }]);
  expect(pub.cost.data.records).toMatchObject([{ fields: { estimated_cost_usd: '0' } }]);
  const staff = scopedDashboardWidgets(widgets, report, 'workspace', '');
  expect(staff.visitors.notApplicable).toBe(true);
  expect(staff.exchanges.title).toBe('Completed Signed-in Exchanges');
  expect(staff.exchanges.data.value).toBe(1);
  expect(staff.input.data.series).toMatchObject([{ label: 'Staff model', value: 200 }]);
  expect(staff.cost.data.records).toMatchObject([{ fields: { estimated_cost_usd: null } }]);
  expect(scopedDashboardWidgets(widgets, report, '', '').cost.data.records)
    .toMatchObject([{ fields: { estimated_cost_usd: null } }]);
});
