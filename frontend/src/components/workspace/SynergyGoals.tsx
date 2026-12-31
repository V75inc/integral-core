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
  tracks: Partial<Record<'goal'|'strategy'|'action'|'evidence',string>>;
  choices: Choice[];
  selected?: string | null;
  stale?: boolean;
  installed?: boolean;
  more?: boolean;
};

export function SynergyGoals({records, selected, busy, setup, change, close}: {
  records: GoalRecords;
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
      <Text as="p" variant="body-sm" tone="muted">Create four private tracks for Goals, Strategies, Actions and Evidence. You choose when a goal guides discovery.</Text>
      <Button type="button" disabled={busy} variant="outline" onClick={install}>Set up goal tracking</Button>
    </> : <>
      {(!track || Object.keys(records.tracks).length < 4) &&
        <Text variant="body-sm" as="p" tone="danger" role="alert">Some tracks are unavailable. Check access in App details.</Text>}
      {(records.choices.length > 0 || invalid) && <AppSelect variant="field" aria-label="Discovery goal"
        className="min-h-11 rounded-md border border-[var(--field-border)] bg-[var(--field-bg)] px-3 py-2 text-sm hover:border-[var(--field-border-hover)] focus-visible:ring-2 focus-visible:ring-[var(--focus-ring-color)] [&>span]:whitespace-normal [&>span]:[overflow-wrap:anywhere]"
        disabled={busy} value={selected} onValueChange={change}
        options={[
          ...(invalid ? [{value:'stale', label:'Review the goal',disabled:true}] : []),
          {value:'none',label:'Use purpose only'},
          ...records.choices.map(g=>({value:g.id,label:g.title,description:g.target})),
        ]}/>}
      {invalid && <Text as="p" variant="body-sm" tone="danger" role="alert">Discovery is paused. The goal changed, is due for review or is unavailable. Choose a goal or use the purpose alone.</Text>}
      {goal ? <>
        <Text as="p" variant="body-sm" weight="medium">Target · {goal.target}</Text>
        {goal.focus && <Text as="p" variant="body-sm">Look for · {goal.focus}</Text>}
        <Text as="p" variant="body-sm" tone="muted">DeepSeek receives the goal title, target and search guidance alongside the purpose. Changes pause discovery until you review the goal again.</Text>
      </> : track && !invalid && <Text as="p" variant="body-sm" tone="muted">
        {records.choices.length ? 'Choose one goal to focus the search, or keep the workspace purpose.' : 'Set a goal to Ready with a current review date. Use one line for the title (130 characters), target and optional guidance (180 characters each).'}
      </Text>}
      {records.more && <Text as="p" variant="body-sm" tone="muted">Showing ready goals from the 25 most recently updated entries and the current selection.</Text>}
    </>}
  </section>;
}
