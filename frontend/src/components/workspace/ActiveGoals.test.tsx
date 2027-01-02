import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, describe, expect, it } from 'vitest';
import { FeedWidget } from '../views/FeedWidget';
import { ActiveGoals } from './ActiveGoals';
import { goalFeedRows } from './goalFeed';

afterEach(cleanup);

const status = {
  running: true,
  policy: {
    enabled: true, purpose: 'discovery', identity: 'service', needs: false,
    offers: false, suggest: true, spare: 0, inbox: false, chat: false,
    first: 'field', operation: '', execute: false, dry_run: true, external: false,
    intent: 'Reduce delays', priorities: 'No extra vehicles',
    parallel_goals: ['Improve utilisation', 'Keep cargo fresh'],
    parallel_guidance: [{ outcome: 'Keep cargo fresh', measure: 'Fewer losses' }],
  },
};
const feed = {
  view: { id: 'feed', name: 'Feed', type: 'feed', track_id: 'goals' },
  entries: [], isLoading: false, onEntryOpen: () => {},
  viewContext: 'track-list' as const,
};

function Destination() {
  const { pathname, state } = useLocation();
  return <output>{pathname}#{state?.fieldGoal}</output>;
}

describe('Goals in the private Track feed', () => {
  it('distinguishes live outcomes from saved notes, including during pause', () => {
    const { goals, summary } = goalFeedRows(status, '', 1, false);
    expect(goals.map(g => g.index)).toEqual([0, 1, 2]);
    expect(summary).toBe('3 active goals · 1 saved note');
    expect(goalFeedRows({ ...status, running: false }, '', 0, false).summary)
      .toBe('3 paused goals · 0 saved notes');
    expect(goalFeedRows(status, 'vehicles', 1, false).goals.map(g => g.index)).toEqual([0]);
    expect(goalFeedRows(status, '', 1, true).goals).toEqual([]);
    expect(goalFeedRows(status, 'missing', 1, false).goals).toEqual([]);
  });

  it('opens the original Field index from a filtered list even with no native notes', () => {
    const { goals } = goalFeedRows(status, 'LOSSES cargo', 0, false);
    render(<MemoryRouter>
      <FeedWidget {...feed} feedRows={{ leading: <ActiveGoals app="synergy" running goals={goals} /> }} />
      <Destination />
    </MemoryRouter>);
    expect(screen.queryByText('No entries yet')).toBeNull();
    fireEvent.click(screen.getByRole('link', { name: /Keep cargo fresh/ }));
    expect(screen.getByRole('status').textContent).toBe('/apps/synergy#2');
  });

  it('omits private rows in shared and embedded feeds', () => {
    for (const scope of [{ publicToken: 'shared' }, { viewContext: undefined }]) {
      const result = render(<FeedWidget {...feed} {...scope} feedRows={{ leading: <span>Private goal</span> }} />);
      expect(screen.queryByText('Private goal')).toBeNull();
      expect(screen.getByText('No entries yet')).toBeTruthy();
      result.unmount();
    }
  });
});
