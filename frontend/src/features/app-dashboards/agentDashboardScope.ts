import type { DashboardWidget } from '../../api/dashboards';

interface Usage {
  model_calls: number;
  token_covered_calls: number;
  price_covered_calls: number;
  input_tokens: number | null;
  output_tokens: number | null;
  estimated_cost_usd: string | null;
}

interface ModelUsage extends Usage { provider: string; model: string }

export interface ComparisonRow extends Usage {
  profile_key: string;
  agent_name: string;
  channel: 'public_web_chat' | 'signed_in_chat';
  public_visitors: number | null;
  public_exchanges: number | null;
  completed_staff_runs: number | null;
  median_server_ms?: number | null;
  median_runtime_ms?: number | null;
  models?: ModelUsage[];
}

export interface AgentReport {
  from_utc: string;
  through_utc: string;
  rows: ComparisonRow[];
}

export function isAgentUsageWidget(widget: DashboardWidget) {
  return widget.data_source.kind === 'declared_query' &&
    ['web_chat_metering_overview', 'web_chat_metering_models'].includes(String(widget.data_source.query_key ?? ''));
}

const sum = <T>(rows: T[], read: (row: T) => number | null) =>
  rows.reduce((n, row) => n + (read(row) ?? 0), 0);
const measured = <T>(rows: T[], read: (row: T) => number | null) =>
  rows.some(row => read(row) !== null) ? sum(rows, read) : null;

function cost(rows: Usage[]) {
  const active = rows.filter(row => row.model_calls > 0);
  if (!active.length || active.some(row => row.estimated_cost_usd === null)) return null;
  const decimals = active.map(row => row.estimated_cost_usd!);
  // JSON may encode Decimal using exponent notation. Keep enough significant figures
  // for small usage estimates; do not coerce missing pricing to USD 0.
  const total = decimals.reduce((n, value) => n + Number(value), 0);
  return Number(total.toPrecision(12)).toString();
}

export function scopedDashboardWidgets(
  widgets: DashboardWidget[], report: AgentReport, agent: string, channel: string,
) {
  const rows = report.rows.filter(row =>
    (!agent || row.profile_key === agent) && (!channel || row.channel === channel));
  const publicRows = rows.filter(row => row.channel === 'public_web_chat');
  const staffRows = rows.filter(row => row.channel === 'signed_in_chat');
  const onlyStaff = channel === 'signed_in_chat' ||
    (!!agent && !report.rows.some(row => row.profile_key === agent && row.channel === 'public_web_chat'));
  // Today's subscription covers only one public profile. Do not sum distinct
  // visitors across multiple public profiles if that contract ever expands.
  const publicRow = publicRows.length === 1 ? publicRows[0] : undefined;
  const visitors = publicRow?.public_visitors ?? null;
  const exchanges = publicRow?.public_exchanges ?? null;
  const groups = new Map<string, ModelUsage[]>();
  for (const row of rows) for (const model of row.models ?? []) {
    const key = JSON.stringify([model.provider, model.model]);
    groups.set(key, [...(groups.get(key) ?? []), model]);
  }
  const modelRows = [...groups].map(([id, group]) => ({
    id,
    title: group[0].model,
    fields: {
      calls: sum(group, row => row.model_calls),
      input_tokens: measured(group, row => row.input_tokens),
      output_tokens: measured(group, row => row.output_tokens),
      cost_covered_calls: sum(group, row => row.price_covered_calls),
      estimated_cost_usd: cost(group),
    },
  })).sort((a, b) => b.fields.calls - a.fields.calls || a.title.localeCompare(b.title));
  const fields: Record<string, string | number | null> = {
    users: visitors,
    interactions: onlyStaff ? sum(staffRows, row => row.completed_staff_runs) : exchanges,
    interactions_per_user: visitors && exchanges !== null ? Number((exchanges / visitors).toFixed(1)) : null,
    model_calls: sum(rows, row => row.model_calls),
    input_tokens: measured(rows, row => row.input_tokens),
    output_tokens: measured(rows, row => row.output_tokens),
    tokens_measured_calls: sum(rows, row => row.token_covered_calls),
    cost_measured_calls: sum(rows, row => row.price_covered_calls),
    estimated_cost_usd: cost(rows),
    median_server_ms: publicRow?.median_server_ms ?? null,
    median_runtime_ms: publicRow?.median_runtime_ms ?? null,
    from_utc: report.from_utc,
    through_utc: report.through_utc,
  };
  const label = agent ? report.rows.find(row => row.profile_key === agent)?.agent_name ?? 'Selected agent' : 'All agents';
  return Object.fromEntries(widgets.filter(isAgentUsageWidget).map(widget => {
    const { type, data_source: source } = widget;
    const model = source.query_key === 'web_chat_metering_models';
    const field = String(source.field ?? '');
    const title = onlyStaff && field === 'interactions' ? 'Completed Signed-in Exchanges' : widget.title;
    const notApplicable = onlyStaff && (field === 'users' || field === 'interactions_per_user' ||
      (type === 'record_summary' && JSON.stringify(widget.config).includes('median_server_ms')));
    const data: Record<string, unknown> = { drill_through_supported: false };
    if (notApplicable) {
      data.value = 'Public chat only';
    } else if (type === 'metric_card') {
      data.value = fields[field] ?? '—';
    } else if (type === 'record_summary') {
      data.records = model ? modelRows.slice(0, Number(widget.config?.max_records ?? 10)) : [{ id: 'scope', title: label, fields }];
      data.total_matched = model ? modelRows.length : 1;
    } else if (type === 'chart_bar' && model && (field === 'input_tokens' || field === 'output_tokens')) {
      data.series = modelRows.flatMap(row => row.fields[field] === null ? [] :
        [{ key: row.id, label: row.title, value: row.fields[field] }]);
    } else {
      data.error = 'This widget does not support the selected agent scope';
    }
    return [widget.id, { title, data, notApplicable }];
  }));
}
