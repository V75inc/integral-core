import { useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { Link } from 'react-router-dom';
import { SynergySettings } from './Synergy';
import { Button } from '../ui';
import { Surface, Text } from '../../ui';
import type { GoalRow } from './goalFeed';

export function ManageGoals({ workspace }: { workspace: string }) {
  const [editing, setEditing] = useState(false);
  return (
    <>
      <Button variant="outline" size="sm" onClick={() => setEditing(true)}>Manage goals</Button>
      {editing && <SynergySettings id={workspace} close={() => setEditing(false)} />}
    </>
  );
}

export function ActiveGoals({ goals, app, running }: {
  goals: GoalRow[];
  app: string;
  running: boolean;
}) {
  return goals.map(({ title, index }) => (
    <Link
      key={index}
      to={'/apps/' + app}
      state={{ fieldGoal: index }}
      data-field-goal={index}
      className="group relative isolate grid min-w-0 grid-cols-[auto_minmax(0,1fr)_auto] items-start gap-x-5 rounded-[var(--radius-input)] px-3 py-4 outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus-ring-color)]"
    >
      <Surface as="span" tone="panel" radius="input" border="none" aria-hidden className="pointer-events-none absolute inset-0 -z-10 opacity-0 transition-opacity duration-fast group-hover:opacity-100" />
      <span aria-hidden className="mt-[7px] block h-2.5 w-2.5 rounded-full bg-[var(--brand-accent)]" />
      <span className="min-w-0 [overflow-wrap:anywhere]">
        <Text as="span" variant="heading-md" className="block">{title}</Text>
        <Text as="span" variant="body" tone="muted" className="mt-1 block">
          {running ? 'Active goal' : 'Paused goal'} · View in Field
        </Text>
      </span>
      <Text variant="body" tone="muted" className="mt-1"><ChevronRight size={16} aria-hidden /></Text>
    </Link>
  ));
}
