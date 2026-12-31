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

function setup(intent: string) {
  const data = {
    version: 'v1', owner: true, actionsAllowed: false, reviewer: 'Observer',
    labels: { unit: null }, expires: 2_000_000_000, running: true,
    discovery: { defaultIntent: broad, calls: 4, sources: [
      { track: 'Journal', type: 'Post' }, { track: 'Update', type: 'Post' },
    ] },
    policy: { enabled: true, intent, suggest: true, needs: true, offers: false, cloud_review: true },
  };
  api.get.mockResolvedValue({ data });
  api.put.mockImplementation((_, {policy}) => Promise.resolve({data: {...data, policy}}));
  render(<SynergySettings id="workspace" close={vi.fn()} back={vi.fn()} />);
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
