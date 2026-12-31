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

function setup(intent: string, records?: GoalRecords) {
  const data = {
    records, version: 'v1', owner: true, actionsAllowed: false, reviewer: 'Observer',
    labels: { unit: null }, expires: 2_000_000_000, running: true,
    discovery: { defaultIntent: broad, calls: 4, sources: [
      { track: 'Journal', type: 'Post' }, { track: 'Update', type: 'Post' },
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
  expect(screen.getByText(/Look for · Weekend tutors/)).toBeVisible();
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
