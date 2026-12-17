import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { TasksPage } from './TasksPage';
import { TasksView } from './TasksView';
import type { TaskPage, TaskSummary } from '../../api/tasks';
import { AssistantDockProvider, useAssistantDock } from '../../context/AssistantDockContext';
import { AssistantViewTabs } from '../../features/ai-chat/inbox/AssistantViewTabs';

const { list, destinations, create, scope, user } = vi.hoisted(() => ({
  list: vi.fn(),
  destinations: vi.fn(),
  create: vi.fn(),
  scope: { workspaceId: 'workspace-a' },
  user: { id: 'principal-a' },
}));
vi.mock('../../api/tasks', () => ({ tasksApi: { list, destinations, create } }));
vi.mock('../../context/ScopeContext', () => ({ useScopeOptional: () => ({ scope }) }));
vi.mock('../../context/AuthContext', () => ({ useAuthOptional: () => ({ user }) }));
vi.mock('../../context/CrumbsContext', () => ({ useSetCrumbs: () => undefined }));
vi.mock('../../features/ai-chat/inbox/useAgentInbox', () => ({ useAgentInbox: () => ({ actionableCount: 2 }) }));

const fixture = (overrides: Partial<TaskSummary> = {}): TaskSummary => ({
  entry_id: 'entry-a', href: '/entries/entry-a', outcome: 'Review contract',
  outcome_truncated: false, record_status: 'active', resident_assignment: 'assigned',
  assignment_readiness: 'awaiting_execution_policy', due_date: '2026-12-11',
  ...overrides,
});
const page = (items: TaskSummary[], workspace_id = 'workspace-a', next_cursor: string | null = null): TaskPage => ({ workspace_id, items, next_cursor });
const view = () => <MemoryRouter><TasksView /></MemoryRouter>;

beforeEach(() => {
  scope.workspaceId = 'workspace-a';
  user.id = 'principal-a';
  list.mockReset();
  destinations.mockReset();
  create.mockReset();
});
afterEach(cleanup);

describe('Tasks', () => {
  it('exposes Tasks beside Chat and Inbox in the shared assistant tabs', async () => {
    function SelectedView() {
      const { view } = useAssistantDock();
      return view === 'tasks' ? <TasksView /> : <p>{view}</p>;
    }
    list.mockResolvedValue(page([fixture()]));
    render(<MemoryRouter><AssistantDockProvider>
      <AssistantViewTabs /><SelectedView />
    </AssistantDockProvider></MemoryRouter>);
    expect(screen.getByRole('button', { name: 'Chat' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /Inbox/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Tasks' }));
    expect(screen.getByRole('button', { name: 'Tasks' })).toHaveAttribute('aria-pressed', 'true');
    expect(await screen.findByRole('link', { name: 'Review contract' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Chat' }));
    expect(screen.queryByRole('link', { name: 'Review contract' })).not.toBeInTheDocument();
  });

  it('shows canonical links, deadline, and separate lifecycle and assignment state', async () => {
    list.mockResolvedValue(page([fixture(), fixture({
      entry_id: 'entry-b', href: '/entries/entry-b', outcome: 'Collect samples',
      record_status: 'archived', assignment_readiness: 'paused',
    })]));
    render(<MemoryRouter><TasksPage /></MemoryRouter>);
    expect(screen.getByRole('heading', { name: 'Tasks' })).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'Review contract' })).toHaveAttribute('href', '/entries/entry-a');
    expect(screen.getByText('Awaiting execution policy')).toBeInTheDocument();
    expect(screen.getByText('Blocked: resident assignments paused')).toBeInTheDocument();
    expect(screen.getByText('Active record')).toBeInTheDocument();
    expect(screen.getByText('Archived record')).toBeInTheDocument();
    expect(screen.getAllByText('Due 2026-12-11')).toHaveLength(2);
    expect(screen.getAllByText('Assigned to Integral')).toHaveLength(2);
    expect(screen.queryByText('Completed')).not.toBeInTheDocument();
  });

  it('distinguishes verified completion, cancellation, blockers and unavailable sources', async () => {
    const venue = { entry_id: 'entry-a', href: '/entries/entry-a', title: 'Venue brief', revision: 4 };
    const proof = { entry_id: 'proof', href: '/entries/proof', title: 'Approval evidence', revision: 2 };
    const owner = { entry_id: 'owner', href: '/entries/owner', title: 'Mira Sol', revision: 1 };
    const tracking = {
      status: 'completed' as const, owner_state: 'linked' as const, owner,
      project_state: 'unavailable' as const, project: null, blocker: null,
      dependency_state: 'none' as const, dependencies: [],
      completion: 'verified' as const, evidence: proof,
    };
    list.mockResolvedValueOnce(page([
      fixture({ outcome: 'Venue brief', tracking }),
      fixture({ entry_id: 'entry-b', href: '/entries/entry-b', outcome: 'Guest list', tracking: {
        ...tracking, status: 'blocked', owner_state: 'unset', owner: null,
        blocker: 'Await venue approval', dependency_state: 'blocked',
        dependencies: [{ source: venue, status: 'completed', completion: 'unverified' }],
        completion: 'not_claimed', evidence: null,
      }}),
      fixture({ entry_id: 'entry-c', href: '/entries/entry-c', outcome: 'Print proof', tracking: {
        ...tracking, status: 'cancelled', completion: 'not_claimed', evidence: null,
      }}),
    ])).mockResolvedValueOnce(page([fixture({ outcome: 'Venue brief', tracking: {
      ...tracking, owner_state: 'unavailable', owner: null, completion: 'unverified', evidence: null,
    }})]));
    render(view());
    expect(await screen.findByText('Completed (recorded) · Evidence verified')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Approval evidence' })).toHaveAttribute('href', '/entries/proof');
    expect(screen.getAllByRole('link', { name: 'Mira Sol' })[0]).toHaveAttribute('href', '/entries/owner');
    expect(screen.getByText('Recorded blocker: Await venue approval')).toBeInTheDocument();
    expect(screen.getByText('Outstanding dependencies')).toBeInTheDocument();
    expect(screen.getByText('Cancelled')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByText('Completed (recorded) · Completion unverified')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Approval evidence' })).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Mira Sol' })).not.toBeInTheDocument();
  });

  it('loads more even when the first declared-candidate page is sparse', async () => {
    list.mockResolvedValueOnce(page([], 'workspace-a', 'next')).mockResolvedValueOnce(page([fixture()]));
    render(view());
    fireEvent.click(await screen.findByRole('button', { name: 'Load more' }));
    expect(await screen.findByRole('link', { name: 'Review contract' })).toBeInTheDocument();
    expect(list.mock.calls[1][1]).toBe('next');
  });

  it('refreshes current records and clears old data after a read refusal', async () => {
    list.mockResolvedValueOnce(page([fixture()])).mockRejectedValueOnce(new Error('Not available'));
    render(view());
    await screen.findByRole('link', { name: 'Review contract' });
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Review contract' })).not.toBeInTheDocument();
  });

  it('does not publish delayed data from a previous workspace', async () => {
    let resolveOld!: (value: TaskPage) => void;
    list.mockImplementationOnce(() => new Promise(resolve => { resolveOld = resolve; }));
    list.mockResolvedValueOnce(page([], 'workspace-b'));
    const rendered = render(view());
    await waitFor(() => expect(list).toHaveBeenCalledTimes(1));
    scope.workspaceId = 'workspace-b';
    rendered.rerender(view());
    await screen.findByText('No visible declared tasks in this workspace.');
    await act(async () => resolveOld(page([fixture()])));
    expect(screen.queryByRole('link', { name: 'Review contract' })).not.toBeInTheDocument();
    expect(list.mock.calls[0][2].aborted).toBe(true);
  });

  it('records only after explicit form submission and refreshes canonical links', async () => {
    list.mockResolvedValueOnce(page([])).mockResolvedValueOnce(page([fixture({ outcome: 'Review Harborlight venue brief' })]));
    destinations.mockResolvedValue({ workspace_id: 'workspace-a', truncated: false, items: [{
      track_id: 'track-a', track_title: 'Harborlight', entry_type_id: 'type-a',
      entry_type_name: 'Commitment', due_date_mapped: true, outcome_max_length: 200,
    }] });
    create.mockResolvedValue({ entry: { id: 'entry-a' } });
    render(view());
    fireEvent.click(screen.getByRole('button', { name: 'New task' }));
    await screen.findByRole('option', { name: 'Harborlight / Commitment' });
    fireEvent.change(screen.getByLabelText('Requested outcome'), { target: { value: 'Review Harborlight venue brief' } });
    fireEvent.change(screen.getByLabelText('Requested deadline (optional)'), { target: { value: '2026-12-12' } });
    fireEvent.change(screen.getByLabelText('Context and uncertainties (optional)'), { target: { value: 'Headcount uncertain' } });
    expect(create).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Record task' }));
    expect(await screen.findByRole('link', { name: 'Review Harborlight venue brief' })).toHaveAttribute('href', '/entries/entry-a');
    expect(create).toHaveBeenCalledTimes(1);
    expect(create.mock.calls[0].slice(0, 2)).toEqual(['workspace-a', {
      track_id: 'track-a', entry_type_id: 'type-a', outcome: 'Review Harborlight venue brief',
      due_date: '2026-12-12', notes: 'Headcount uncertain',
    }]);
  });

  it('requires a selected workspace and principal before requesting tasks', () => {
    scope.workspaceId = '';
    render(view());
    expect(screen.getByText('Select a workspace to view tasks.')).toBeInTheDocument();
    expect(list).not.toHaveBeenCalled();
  });
});
