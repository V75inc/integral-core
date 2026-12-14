import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Select, Text } from '../../ui';
import { Button } from '../../components/ui';
import apiClient from '../../api/client';

interface ComparisonRow {
  profile_key: string;
  agent_name: string;
  channel: 'public_web_chat' | 'signed_in_chat';
  public_visitors: number | null;
  public_exchanges: number | null;
  completed_staff_runs: number | null;
  model_calls: number;
  token_covered_calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
  price_covered_calls: number;
  estimated_cost_usd: string | null;
}

const count = (value: number | null) => value === null ? '—' : value.toLocaleString();
const channels = {
  public_web_chat: 'Public Web Chat',
  signed_in_chat: 'Signed-in Chat',
} as const;

export function AgentUsageComparison({ appId, dashboardId }: { appId: string; dashboardId: string }) {
  const [open, setOpen] = useState(false);
  const [agent, setAgent] = useState('');
  const [channel, setChannel] = useState('');
  const query = useQuery({
    queryKey: ['agent-usage-comparison', appId, dashboardId],
    queryFn: async () => {
      const { data } = await apiClient.get<{ rows: ComparisonRow[] }>(
        `/apps/${appId}/dashboards/${dashboardId}/agent-usage`,
      );
      return data.rows;
    },
    enabled: open,
    staleTime: 60_000,
    retry: false,
  });
  const rows = query.data ?? [];
  const agents = [...new Map(rows.map(row => [row.profile_key, row.agent_name])).entries()];
  const filtered = rows.filter(row => (!agent || agent === row.profile_key) && (!channel || channel === row.channel));

  return (
    <section aria-label="Agent comparison" className="dashboard-widget mb-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <Text as="h3" variant="body" weight="semibold">Agent Comparison</Text>
          <Text as="p" variant="meta" tone="muted">Last 24 hours · Configured public agent and your signed-in agent activity</Text>
        </div>
        <Button size="sm" variant="outline" aria-expanded={open} onClick={() => setOpen(v => !v)}>
          {open ? 'Hide comparison' : 'Compare agents'}
        </Button>
      </div>
      {open && <>
        <div className="flex flex-wrap items-end gap-3">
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
