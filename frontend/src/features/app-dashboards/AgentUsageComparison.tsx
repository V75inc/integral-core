import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { Select, Text } from '../../ui';
import { Button } from '../../components/ui';
import apiClient from '../../api/client';

import type { AgentReport, ComparisonRow } from './agentDashboardScope';

const count = (value: number | null) => value === null ? '—' : value.toLocaleString();
const channels = {
  public_web_chat: 'Public Web Chat',
  signed_in_chat: 'Signed-in Chat',
} as const;

export function useAgentUsageReport(appId: string, dashboardId: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ['agent-usage-comparison', appId, dashboardId],
    queryFn: async (): Promise<AgentReport | null> => {
      try {
        const { data } = await apiClient.get<AgentReport>(
          `/apps/${appId}/dashboards/${dashboardId}/agent-usage`,
        );
        return data;
      } catch (error) {
        const status = isAxiosError(error) ? error.response?.status : undefined;
        // A definitive denial replaces the previous cached report. Throwing
        // here would leave its rows available after a failed background fetch.
        if (status === 401 || status === 403 || status === 404) return null;
        throw error;
      }
    },
    enabled: enabled && !!dashboardId,
    staleTime: 60_000,
    refetchInterval: 60_000,
    retry: false,
  });
}

export function AgentUsageComparison({ query, agent, channel, setAgent, setChannel }: {
  query: ReturnType<typeof useAgentUsageReport>;
  agent: string;
  channel: string;
  setAgent: (value: string) => void;
  setChannel: (value: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const rows: ComparisonRow[] = query.data?.rows ?? [];
  const agents = [...new Map(rows.map(row => [row.profile_key, row.agent_name])).entries()];
  const filtered = rows.filter(row => (!agent || agent === row.profile_key) && (!channel || channel === row.channel));

  if (query.data === null) {
    return (
      <section aria-label="Dashboard agent filters" className="dashboard-widget dashboard-agent-scope">
        <p role="alert">Agent activity is unavailable for this dashboard.</p>
        <div className="dashboard-agent-scope__controls">
          <Button variant="outline" size="sm" disabled={query.isFetching} onClick={() => void query.refetch()}>
            Try again
          </Button>
        </div>
      </section>
    );
  }

  return (
    <section aria-label="Dashboard agent filters" className="dashboard-widget dashboard-agent-scope">
      <div className="dashboard-agent-scope__heading">
        <div>
          <Text as="h3" variant="body" weight="semibold">Agent Scope</Text>
          <Text as="p" variant="meta" tone="muted">Last 24 hours · Filters the dashboard below</Text>
        </div>
        <Button size="sm" variant="outline" aria-expanded={open} onClick={() => setOpen(v => !v)}>
          {open ? 'Hide comparison' : 'Compare agents'}
        </Button>
      </div>
      <div className="dashboard-agent-scope__controls">
          <label className="dashboard-picker"><Text as="span" variant="meta" tone="muted">Agent</Text>
            <Select value={agent} onChange={event => setAgent(event.target.value)}>
              <option value="">All agents</option>
              {agents.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </Select>
          </label>
          <label className="dashboard-picker"><Text as="span" variant="meta" tone="muted">Channel</Text>
            <Select value={channel} onChange={event => setChannel(event.target.value)}>
              <option value="">All channels</option>
              {Object.entries(channels).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
            </Select>
          </label>
          <Button variant="outline" size="sm" disabled={query.isFetching} onClick={() => void query.refetch()}>Refresh data</Button>
        </div>
        {open && <>
        {query.isPending ? <p role="status">Loading agent activity…</p> :
          query.isError && rows.length === 0 ? <p role="alert">Couldn’t load the comparison. No partial totals are shown.</p> :
          <>
            {query.isError && <p role="alert">Refresh failed. Showing the previous results.</p>}
            {filtered.length === 0 ? <p>No measured activity for this selection.</p> :
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead><tr>{['Agent', 'Channel', 'Visitors', 'Exchanges', 'Staff runs', 'Model calls', 'Input', 'Output', 'Est. cost (USD)'].map(
                    title => <th key={title} scope="col" className="px-2 py-2 font-medium">{title}</th>,
                  )}</tr></thead>
                  <tbody>{filtered.map(row => <tr key={`${row.profile_key}:${row.channel}`} className="border-t">
                    <th scope="row" className="px-2 py-2 font-medium">{row.agent_name}</th>
                    <td className="px-2 py-2">{channels[row.channel]}</td>
                    {[row.public_visitors, row.public_exchanges, row.completed_staff_runs, row.model_calls,
                      row.input_tokens, row.output_tokens].map((value, index) =>
                        <td key={index} className="px-2 py-2 tabular-nums">{count(value)}</td>)}
                    <td className="px-2 py-2">
                      {row.estimated_cost_usd ?? 'Not reported'}<br />
                      <span className="text-xs">{row.price_covered_calls} of {row.model_calls} priced</span>
                    </td>
                  </tr>)}</tbody>
                </table>
              </div>}
            <Text as="p" variant="meta" tone="muted">Input and output show reported tokens only. Signed-in runs are not public exchanges.</Text>
          </>}
      </>}
    </section>
  );
}
