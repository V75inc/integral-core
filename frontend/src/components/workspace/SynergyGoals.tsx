import { useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight } from 'lucide-react';
import { invalidateWorkspaceListCaches } from '../../queryKeys';
import { Text } from '../../ui';
import { Button } from '../ui';
import { AppSelect } from '../ui/AppSelect';

type Choice = {
  id: string;
  version: string;
  title: string;
  target: string;
  focus: string;
  path: string;
};

export type GoalRecords = {
  tracks: Partial<Record<'outcome'|'goal'|'strategy'|'action'|'evidence',string>>;
  choices: Choice[];
  selected?: string | null;
  stale?: boolean;
  installed?: boolean;
  bound?: boolean;
  more?: boolean;
};

export function SynergyGoals({records, outcomeSetup, selected, busy, setup, change, close}: {
  records: GoalRecords;
  outcomeSetup?: boolean;
  selected: string;
  busy: boolean;
  setup: () => Promise<boolean>;
  change: (id:string) => void;
  close: () => void;
}) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const goal = records.choices.find(row => row.id === selected);
  const track = records.tracks.goal;
  const invalid = selected !== 'none' && !goal;
  const install = async () => {
    if (!await setup()) return;
    void invalidateWorkspaceListCaches(client);
    void client.invalidateQueries({queryKey:['tracks']});
    void client.invalidateQueries({queryKey:['app-menu', 'tracks']});
  };

  if (records.tracks.outcome || (outcomeSetup && !records.installed)) {
    const path = records.tracks.outcome;
    return <section aria-label="Outcomes" className="space-y-2">
      <Text as="p" variant="body-sm">Each outcome has its own guardrails and sources. You can save a draft before discovery is enabled.</Text>
      {path ? <Button type="button" variant="ghost" disabled={busy} icon={<ArrowUpRight size={15} aria-hidden/>}
        onClick={()=>{close();navigate('/tracks/'+encodeURIComponent(path));}}>Open Outcomes</Button>
        : <Button type="button" variant="outline" disabled={busy} onClick={install}>Set up Outcomes</Button>}
    </section>;
  }
  return <section className="space-y-2 [overflow-wrap:anywhere]" aria-labelledby="synergy-goal-label">
    <div className="flex items-center flex-wrap justify-between gap-2">
      <Text id="synergy-goal-label" variant="heading-sm">Goal</Text>
      {track && <Button type="button" variant="ghost" size="sm" disabled={busy}
        icon={<ArrowUpRight size={15} aria-hidden />} onClick={()=>{
          close();
          navigate('/tracks/'+encodeURIComponent(track));
        }}>Open Goals</Button>}
    </div>
    {!records.installed ? <>
      <Text as="p" variant="body-sm" tone="muted">Keep a private record of an outcome, approaches, decisions and evidence. Linking a goal does not start discovery.</Text>
      <Button type="button" disabled={busy} variant="outline" onClick={install}>Set up goal tracking</Button>
    </> : <>
      {(!track || Object.keys(records.tracks).length < 4) &&
        <Text variant="body-sm" as="p" tone="danger" role="alert">Some tracks are unavailable. Check access in App details.</Text>}
      {!records.bound && (records.choices.length > 0 || invalid) && <AppSelect variant="field" aria-label="Discovery goal"
        className="min-h-11 rounded-md border border-[var(--field-border)] bg-[var(--field-bg)] px-3 py-2 text-sm hover:border-[var(--field-border-hover)] focus-visible:ring-2 focus-visible:ring-[var(--focus-ring-color)] [&>span]:whitespace-normal [&>span]:[overflow-wrap:anywhere]"
        disabled={busy} value={selected} onValueChange={change}
        options={[
          ...(invalid ? [{value:'stale', label:'Review the goal',disabled:true}] : []),
          {value:'none',label:'Use purpose only'},
          ...records.choices.map(g=>({value:g.id,label:g.title,description:g.target})),
        ]}/>}
      {invalid && <Text as="p" variant="body-sm" tone="danger" role="alert">Discovery is paused. Check the goal, its review date and your access.</Text>}
      {goal ? <>
        {records.bound && <Text as="p" variant="body-sm" weight="medium">{goal.title}</Text>}
        {goal.target && <Text as="p" variant="body-sm" weight="medium">Target · {goal.target}</Text>}
        {goal.focus && <Text as="p" variant="body-sm">Intent and boundaries · {goal.focus}</Text>}
        <Text as="p" variant="body-sm" tone="muted">DeepSeek receives the outcome and any measure or boundaries you provide. Changes pause discovery until reviewed.</Text>
      </> : track && !invalid && <Text as="p" variant="body-sm" tone="muted">
        {records.choices.length ? 'Choose one goal to focus the search, or keep the workspace purpose.' : 'Set an outcome to Ready. A measure, boundaries and review date are optional.'}
      </Text>}
      {records.more && <Text as="p" variant="body-sm" tone="muted">Showing ready goals from the 25 most recently updated entries and the current selection.</Text>}
    </>}
  </section>;
}
