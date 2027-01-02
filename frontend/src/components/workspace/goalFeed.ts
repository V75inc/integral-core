import type { Entry } from '../../types';
import type { SynergyStatus } from './Synergy';

export type GoalRow = { index: number; title: string };

function matches(words: string[], fields: unknown[]) {
  const text = fields.filter(value => typeof value === 'string' || typeof value === 'number')
    .join(' ').toLowerCase();
  return words.every(word => text.includes(word));
}

export function goalNoteFilter(query: string) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return (entry: Entry) => matches(words, [entry.title, entry.body, ...Object.values(entry.custom_fields ?? {})]);
}

// These are live, owner-scoped outcomes. Never put them in the shared
// Entry cache or convert them into editable notes. The original position
// identifies the corresponding goal in the Field, even after filtering.
export function goalFeedRows(
  { policy, running }: Pick<SynergyStatus, 'policy' | 'running'>,
  query: string,
  notes: number | undefined,
  entryOnly: boolean,
) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const goals: GoalRow[] = [];
  let total = 0;
  [policy.intent, ...(policy.parallel_goals ?? [])].forEach((title, index) => {
    if (!title?.trim()) return;
    total++;
    if (entryOnly) return;
    const details = index === 0 ? policy : policy.parallel_guidance?.find(g => g.outcome === title);
    if (matches(words, [title, details?.priorities, details?.measure])) goals.push({ index, title });
  });
  const state = running ? 'active' : 'paused';
  const summary = [total + ' ' + state + (total === 1 ? ' goal' : ' goals')];
  if (notes !== undefined) summary.push(notes + (notes === 1 ? ' saved note' : ' saved notes'));
  return { goals, summary: summary.join(' · ') };
}
