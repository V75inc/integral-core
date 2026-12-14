import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import apiClient from '../../../api/client';
import { AgentUsageComparison } from '../AgentUsageComparison';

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
      price_covered_calls: 1, estimated_cost_usd: '0' },
  ] } });
  const query = new QueryClient();
  render(<QueryClientProvider client={query}><AgentUsageComparison appId="a" dashboardId="d" /></QueryClientProvider>);
  expect(apiClient.get).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button', { name: 'Compare agents' }));
  expect(await screen.findByRole('rowheader', { name: 'Tris' })).toBeVisible();
  expect(screen.getByRole('rowheader', { name: 'Workspace Agent' })).toBeVisible();
  expect(screen.getByText('Not reported')).toBeVisible();
  expect(screen.getByText(/^0$/)).toBeVisible();
  fireEvent.change(screen.getByLabelText('Channel'), { target: { value: 'signed_in_chat' } });
  expect(screen.queryByRole('rowheader', { name: 'Tris' })).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText('Agent'), { target: { value: 'tris' } });
  expect(screen.getByText('No measured activity for this selection.')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Channel'), { target: { value: '' } });
  expect(screen.getByRole('rowheader', { name: 'Tris' })).toBeVisible();
});
