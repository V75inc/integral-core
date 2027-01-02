import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import type { GoalRecords } from './SynergyGoals';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { SynergySettings } from './Synergy';

const api = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));
vi.mock('../../api/client', () => ({ default: api }));

afterEach(() => {
  cleanup();
  vi.resetAllMocks();
});

const mission = 'Find tutors for weekend workshops.';
const broad = 'Find useful connections across approved sources.';

function setup(intent: string, records?: GoalRecords,parallel=false) {
  const data = {
    records, version: 'v1', owner: true, actionsAllowed: false, reviewer: 'Observer',
    labels: { unit: null }, expires: 2_000_000_000, running: true,
    discovery: { defaultIntent: broad, parallelGoals:parallel, independentGuidance:parallel, calls: 4, sources: [
      { track: 'Operations', type: 'Shipment' }, { track: 'Telemetry', type: 'Event' },
    ] },
    policy: { enabled: true, intent, suggest: true, needs: true, offers: false, cloud_review: true },
  };
  api.get.mockResolvedValue({ data });
  api.put.mockImplementation((_, {policy, goal}) => Promise.resolve({data: {
    ...data, policy, records:records && {...records, stale:false, selected:goal?.id ?? null},
  }}));
  render(<MemoryRouter>
    <QueryClientProvider client={new QueryClient()}>
      <SynergySettings id="workspace" close={vi.fn()} back={vi.fn()} />
    </QueryClientProvider>
  </MemoryRouter>);
}

it('restores broad discovery without changing source grants or reusing consent', async () => {
  setup(mission);
  const field = await screen.findByRole('textbox', {name:'Purpose'});
  expect(field).toHaveValue(mission);
  fireEvent.click(screen.getByRole('button', {name:'Use broad discovery'}));
  expect(field).toHaveFocus();
  expect(screen.getByText(broad)).toBeVisible();
  const save = screen.getByRole('button', {name:'Save Synergy'});
  expect(save).toBeDisabled();
  const agree = screen.getByRole('checkbox', {name:/Allow DeepSeek/});
  expect(agree).not.toBeChecked();
  expect(api.put).not.toHaveBeenCalled();
  fireEvent.click(agree);
  fireEvent.click(save);
  await screen.findByText(/Saved\. Observation enabled/);
  expect(api.put.mock.calls[0][1].policy).toMatchObject({
    intent: broad, cloud_review: true, watch_sources: true, needs: true, offers: false,
  });
});

it('lets the owner narrow the default and validates the mission before review', async () => {
  setup('');
  const field = await screen.findByRole('textbox', {name:'Purpose'});
  expect(screen.getByText('Broad discovery')).toBeVisible();
  const agree = screen.getByRole('checkbox', {name:/Allow DeepSeek/});
  fireEvent.change(field, {target: {value: 'Hi'}});
  expect(agree).toBeDisabled();
  fireEvent.change(field, {target: {value: mission}});
  expect(agree).not.toBeChecked();
  fireEvent.click(agree);
  fireEvent.click(screen.getByRole('button', {name:'Save Synergy'}));
  await screen.findByText(/Saved\. Observation enabled/);
  expect(api.put.mock.calls[0][1].policy.intent).toBe(mission);
});

const ready = {
  id: 'ready-goal', version: '2@today', title: 'Practical skills',
  target: 'Ten learners publish a working page', focus: 'Weekend tutors', path: '/entry',
};
const records: GoalRecords = {
  installed: true, choices: [ready],
  tracks: {goal:'goals', strategy:'strategies', action:'actions', evidence:'evidence'},
};

it('pins only the selected goal revision after separate review, preserving the mission', async () => {
  setup(mission, records);
  fireEvent.click(await screen.findByLabelText('Discovery goal'));
  fireEvent.click(await screen.findByRole('option', {name:/Practical skills/}));
  expect(screen.getByText(/Target · Ten learners/)).toBeVisible();
  expect(screen.getByText(/Intent and boundaries · Weekend tutors/)).toBeVisible();
  const save = screen.getByRole('button', {name:'Save Synergy'});
  const agree = screen.getByRole('checkbox', {name:/Allow DeepSeek/});
  expect(save).toBeDisabled();
  expect(agree).not.toBeChecked();
  expect(api.put).not.toHaveBeenCalled();
  fireEvent.click(agree);
  fireEvent.click(save);
  await screen.findByText(/Saved. Observation enabled/);
  const update = api.put.mock.calls[0][1];
  expect(update.goal).toEqual({id:ready.id, version:ready.version});
  expect(update.policy).toMatchObject({intent:mission, needs:true, offers:false});
});

it('does not silently fall back to broad discovery after losing the selected goal', async () => {
  setup(mission, {...records, stale:true, choices:[]});
  expect(await screen.findByRole('alert')).toHaveTextContent('Discovery is paused');
  const save = screen.getByRole('button', {name:'Save Synergy'});
  expect(save).toBeDisabled();
  fireEvent.click(screen.getByLabelText('Discovery goal'));
  fireEvent.click(await screen.findByRole('option', {name:'Use purpose only'}));
  expect(save).toBeDisabled();
  fireEvent.click(screen.getByRole('checkbox', {name:/Allow DeepSeek/}));
  fireEvent.click(save);
  await screen.findByText(/Saved. Observation enabled/);
  expect(api.put.mock.calls[0][1].goal).toBeNull();
});

it('creates one Outcomes track without authorizing discovery', async () => {
  const data = {version:'v1', recordsOnly:true, owner:true, running:false};
  api.get.mockResolvedValue({data:{...data, records:{installed:false, tracks:{}, choices:[]}}});
  api.put.mockResolvedValue({data:{...data,records:{...records, tracks:{outcome:'new-track'}, choices:[]}}});
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
    <SynergySettings id="workspace" close={vi.fn()} />
  </QueryClientProvider></MemoryRouter>);
  fireEvent.click(await screen.findByRole('button',{name:'Set up Outcomes'}));
  expect(await screen.findByRole('button',{name:'Open Outcomes'})).toBeEnabled();
  expect(api.put).toHaveBeenCalledWith('/workspaces/workspace/features/synergy', {version:'v1',setup:'outcomes'});
  expect(screen.queryByText(/Enable Synergy|Save Synergy|Sources & history|Journal/)).toBeNull();
});

it('keeps an explicitly approved outcome without a target or prewritten plan', async () => {
  const goal = {...ready,title:'Reduce failed deployments',focus:'Production service only',target:''};
  setup(mission,{...records,choices:[goal],bound:true,selected:goal.id});
  expect(await screen.findByText(goal.title)).toBeVisible();
  expect(screen.queryByText(/^Target ·/)).toBeNull();
  expect(screen.queryByLabelText('Discovery goal')).toBeNull();
  expect(screen.getByText(/Production service only/)).toBeVisible();
  expect(api.put).not.toHaveBeenCalled();
});

it('keeps a purpose independent from records and requires review of changed constraints', async () => {
  setup('');
  fireEvent.change(await screen.findByRole('textbox',{name:'Purpose'}),{target:{value:'Reduce delays'}});
  const agree=screen.getByRole('checkbox',{name:/Allow DeepSeek/});
  fireEvent.click(agree);
  fireEvent.change(screen.getByRole('textbox',{name:/What matters/}),{target:{value:'Keep safety checks'}});
  expect(agree).not.toBeChecked();
  fireEvent.change(screen.getByRole('textbox',{name:/Signs of progress/}),{target:{value:'One delay'}});
  fireEvent.click(screen.getByRole('checkbox',{name:/counterexamples/}));
  expect(api.put).not.toHaveBeenCalled();
  fireEvent.click(agree);
  fireEvent.click(screen.getByRole('button',{name:'Save Synergy'}));
  await screen.findByText(/Saved. Observation enabled/);
  expect(api.put.mock.calls[0][1].policy).toMatchObject({intent:'Reduce delays',priorities:'Keep safety checks',
    measure:'One delay',revisit:true,needs:true,offers:false,cloud_review:true});
  expect(api.put.mock.calls[0][1].goal).toBeUndefined();
});

it('keeps each measure with its outcome when editing, removing and saving goals',async()=>{
  setup(mission,undefined,true);
  const add=await screen.findByRole('button',{name:'Add goal'});
  for(const [name,n] of [['Reduce downtime',2],['Prevent outages',3]] as const){
    fireEvent.click(add);
    fireEvent.change(screen.getByLabelText('Goal '+n),{target:{value:name}});
    fireEvent.click(screen.getByText(new RegExp('Priorities and progress for goal '+n)));
    fireEvent.change(screen.getByLabelText('Signs of progress for goal '+n+' (optional)'),{target:{value:'Measure '+n}});
  }
  fireEvent.click(screen.getByRole('button',{name:'Remove goal 2'}));
  expect(screen.getByLabelText('Goal 2')).toHaveValue('Prevent outages');
  const agree=screen.getByRole('checkbox',{name:/Allow DeepSeek/});
  fireEvent.click(agree);
  fireEvent.change(screen.getByLabelText('What matters for goal 2 (optional)'),{target:{value:'Do not change coverage'}});
  expect(agree).not.toBeChecked();
  fireEvent.click(agree);
  fireEvent.click(screen.getByRole('button',{name:'Save Synergy'}));
  await screen.findByText(/Saved. Observation enabled/);
  expect(api.put.mock.calls[0][1].policy.parallel_guidance).toEqual([
    {outcome:'Prevent outages',measure:'Measure 3',priorities:'Do not change coverage'},
  ]);
});
