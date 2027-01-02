import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import type { Entry } from '../../types';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, Route, Routes } from 'react-router-dom';

const track = { id: 't1', title: 'Work', collaborators: [], visibility: 'private' };
const { updateEntry } = vi.hoisted(() => ({ updateEntry: vi.fn() }));
const entry = (n: number, type: string, tags: { id: string }[]) => ({
  id: `e${n}`, track_id: 't1', title: `Entry ${n}`, type, type_id: `type-${type}`, tags, custom_fields: {},
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
});
// The first page of a twelve-entry Track: two tasks and one tagged note.
const page = {
  entries: [entry(1, 'task', []), entry(2, 'task', [{ id: 'urgent' }]), entry(3, 'note', [{ id: 'urgent' }]), entry(4, 'note', [])],
  total: undefined, hasMore: true, nextCursor: 'more',
};

const nativeGoalTrack = {
  ...track, id: 'goals', required_entry_type_id: 'type-goal',
  app: { id: 'synergy', installed_package_slug: 'synergy-observer',
    source_operational_model_slug: 'synergy-observer', lifecycle_state: 'active', workspace_id: 'w1' },
};
const goalTypes = [{ id: 'type-goal', name: 'Goal', form_schema: { fields: [
  { key: 'stage', type: 'select', enum: ['Draft', 'Active', 'Paused', 'Retired'] },
] } }];
const goalQuery = vi.fn((params: { dashboard_filters?: string; sort?: string }) => {
  const status = JSON.parse(params.dashboard_filters ?? '[]')[0]?.value;
  const entries = ['Draft', 'Active', 'Active', 'Active']
    .map((stage, i) => ({ ...entry(i, 'goal', []), track_id: 'goals', custom_fields: { stage } }))
    .filter(e => !status || e.custom_fields.stage === status);
  return { entries, hasMore: false };
});

vi.mock('../../api', async original => ({
  ...(await original<typeof import('../../api')>()),
  tracksApi: {
    getDetail: async (id: string) => id === 'goals'
      ? { track: nativeGoalTrack, entry_types: goalTypes, collaborators: [], views: [] }
      : { track, collaborators: [] },
    get: async () => track,
    getCollaboratorsDetailed: async () => ({ collaborators: [] }),
    getWatchers: async () => ({ watchers: [] }),
    getEntriesPage: async (_id: string, params: { cursor?: string; dashboard_filters?: string; sort?: string }) =>
      _id === 'goals' ? goalQuery(params) : params.cursor ? new Promise(() => {}) : page,
    getEntriesTotal: async () => 12,
    list: async () => [],
  },
  entriesApi: { update: updateEntry },
  entryTypesApi: { list: async () => [] },
  trackViewsApi: { list: async () => [] },
}));
vi.mock('../../api/sharing', () => ({ sharingApi: { getPublicTrackSettings: async () => ({ enabled: false }) } }));
vi.mock('../../context/AuthContext', () => ({ useAuth: () => ({ user: { id: 'u1' } }) }));
vi.mock('../../context/ScopeContext', () => ({
  useScope: () => ({ scope: { workspaceId: 'w1' }, setScope: vi.fn(), workspaces: [] }),
}));
vi.mock('../../context/ConfirmContext', () => ({ useConfirm: () => vi.fn() }));
vi.mock('../../context/ToastContext', () => ({ useToast: () => ({ showToast: vi.fn() }) }));
vi.mock('../../context/ChatPageFocusContext', () => ({
  useChatPageFocus: () => ({ setPageContext: vi.fn(), clearPageContext: vi.fn(), setDialogContext: vi.fn() }),
}));
vi.mock('../../context/CrumbsContext', () => ({ useSetCrumbs: () => {} }));
vi.mock('../../hooks/useDeployment', () => ({ useDeployment: () => ({ collaboration: true }) }));
vi.mock('../../hooks/useRecents', () => ({ useRecents: () => ({ visit: vi.fn() }) }));
vi.mock('../../hooks/useWorkspaceCrumbPrefix', () => ({ useWorkspaceCrumbPrefix: () => [] }));
vi.mock('../../hooks/useRetrieve', () => ({
  useRetrieve: () => ({ results: [], loading: false, error: null, degraded: false, run: vi.fn(), reset: vi.fn() }),
}));
vi.mock('../../utils/entryEditRights', async original => ({
  ...(await original<typeof import('../../utils/entryEditRights')>()),
  useTrackPermissions: () => ({}),
}));
vi.mock('../../components/sidebar/PinButton', () => ({ PinButton: () => null }));
vi.mock('../../components/tracks/detail', async original => ({
  ...(await original<typeof import('../../components/tracks/detail')>()),
  TrackDetailViewChrome: () => null,
  TrackDetailRightRail: () => null,
  TrackCollaboratorsModal: () => null,
  // Stands in for the filter controls: the page owns the selections.
  TrackDetailMainColumn: (props: {
    toolbarAction?: import('react').ReactNode;
    filteredEntries: Entry[]; onEntryPersist: (item: Entry) => Promise<unknown>; setFilterType: (v: string) => void; setFilterTags: (v: string[]) => void;
  }) => (
    <div>
      {props.toolbarAction}
      <button type="button" onClick={() => {
        const current = props.filteredEntries[0];
        if (current) void props.onEntryPersist({ ...current, custom_fields: { stage: 'contacted' } });
      }}>Move card</button>
      <span data-testid="moved">{props.filteredEntries.find(row => row.id === 'e1')?.custom_fields?.stage as string}</span>
      <span data-testid="rows">{props.filteredEntries.length}</span>
      <button type="button" onClick={() => props.setFilterType('task')}>Pick type</button>
      <button type="button" onClick={() => props.setFilterTags(['urgent'])}>Pick tag</button>
      <button type="button" onClick={() => { props.setFilterType(''); props.setFilterTags([]); }}>Clear</button>
    </div>
  ),
}));

import { TrackDetailPage } from '../TrackDetailPage';

class Observer { observe() {} unobserve() {} disconnect() {} }
beforeAll(() => {
  vi.stubGlobal('ResizeObserver', Observer);
  vi.stubGlobal('IntersectionObserver', Observer);
});
afterAll(() => vi.unstubAllGlobals());
afterEach(cleanup);

describe('TrackDetailPage entry count on a paginated Track', () => {
  it('keeps the moved card in its filtered view after the mutation returns a display type', async () => {
    let resolveUpdate!: (entry: Entry) => void;
    updateEntry.mockImplementationOnce(() => new Promise<Entry>(resolve => { resolveUpdate = resolve; }));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/tracks/t1']}>
          <Routes><Route path="/tracks/:id" element={<TrackDetailPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByText(/12 entries/);
    fireEvent.click(screen.getByRole('button', { name: 'Pick type' }));
    fireEvent.click(screen.getByRole('button', { name: 'Move card' }));
    await waitFor(() => expect(updateEntry).toHaveBeenCalledWith('e1', { custom_fields: { stage: 'contacted' } }));
    await waitFor(() => expect(screen.getByTestId('moved')).toHaveTextContent('contacted'));
    resolveUpdate({ ...page.entries[0], type: 'Task display label',
      custom_fields: { stage: 'contacted/saved' } } as unknown as Entry);
    // Read the server's value, not merely the optimistic interim value.
    await waitFor(() => expect(screen.getByTestId('moved')).toHaveTextContent('contacted/saved'));
    expect(screen.getByTestId('rows')).toHaveTextContent('2');
  });

  it('follows type and tag choices and returns to the whole count when cleared', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/tracks/t1']}>
          <Routes><Route path="/tracks/:id" element={<TrackDetailPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.getByText(/12 entries/)).toBeInTheDocument());
    expect(screen.getByTestId('rows')).toHaveTextContent('4');

    fireEvent.click(screen.getByRole('button', { name: 'Pick type' }));
    expect(screen.getByText(/2 shown · 12 entries/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Pick tag' }));
    expect(screen.getByText(/1 shown · 12 entries/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Clear' }));
    expect(screen.getByText(/12 entries/)).not.toHaveTextContent('shown');
  });

  it('counts native Goals by lifecycle before paging and keeps the draft reachable', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/tracks/goals']}>
          <Routes><Route path="/tracks/:id" element={<TrackDetailPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await screen.findByText('3 active outcomes');
    expect(screen.getByTestId('rows')).toHaveTextContent('3');
    expect(goalQuery.mock.calls[0][0]).toMatchObject({
      sort: 'created_at',
      dashboard_filters: JSON.stringify([{ field: 'custom_fields.stage', op: 'eq', value: 'Active' }]),
    });
    fireEvent.click(screen.getByRole('button', { name: 'Outcome status' }));
    fireEvent.click(await screen.findByRole('option', { name: 'Draft' }));
    await screen.findByText('1 draft outcome');
    expect(screen.getByTestId('rows')).toHaveTextContent('1');
    fireEvent.click(screen.getByRole('button', { name: 'Outcome status' }));
    fireEvent.click(await screen.findByRole('option', { name: 'All outcomes' }));
    await screen.findByText('4 outcomes');
    expect(screen.getByTestId('rows')).toHaveTextContent('4');
  });
});
