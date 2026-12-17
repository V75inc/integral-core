import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { tasksApi, type TaskSource, type TaskStatus, type TaskTracking, type TaskSummary } from '../../api/tasks';
import { useScopeOptional } from '../../context/ScopeContext';
import { useAuthOptional } from '../../context/AuthContext';
import { Surface, Text } from '../../ui';
import { Button } from '../ui';
import { TaskCreateForm } from './TaskCreateForm';

const readinessLabels = {
  paused: 'Blocked: resident assignments paused',
  needs_reassignment: 'Blocked: reassignment required',
  needs_task_setup: 'Blocked: task setup required',
  awaiting_execution_policy: 'Awaiting execution policy',
} as const;

const statusLabels: Record<TaskStatus, string> = {
  proposed: 'Proposed', open: 'Open', in_progress: 'In progress',
  blocked: 'Blocked', completed: 'Completed (recorded)', cancelled: 'Cancelled',
};
const dependencyLabels = {
  unmapped: 'Dependencies not mapped', none: 'No recorded dependencies',
  clear: 'Direct dependencies verified', blocked: 'Outstanding dependencies',
  unknown: 'Dependency coverage incomplete',
} as const;

function SourceLink({ source }: { source: TaskSource }) {
  return <Link to={source.href} className="underline [overflow-wrap:anywhere]">{source.title || 'Linked Entry'}</Link>;
}

function TrackingDetails({ tracking }: { tracking: TaskTracking }) {
  const relationLabel = (state: TaskTracking['owner_state']) =>
    state === 'unavailable' ? 'Unavailable' : state === 'unset' ? 'Not recorded' : 'Not mapped';
  return <div className="space-y-1">
    <Text as="p" variant="body-sm" weight="medium">
      {tracking.status ? statusLabels[tracking.status] : 'Workflow status unknown'}
      {tracking.status === 'completed' && (tracking.completion === 'verified' ? ' · Evidence verified' : ' · Completion unverified')}
    </Text>
    {tracking.owner_state !== 'unmapped' && <Text as="p" variant="meta" tone="muted">Owner record: {tracking.owner ? <SourceLink source={tracking.owner} /> : relationLabel(tracking.owner_state)}</Text>}
    {tracking.project_state !== 'unmapped' && <Text as="p" variant="meta" tone="muted">Project: {tracking.project ? <SourceLink source={tracking.project} /> : relationLabel(tracking.project_state)}</Text>}
    {tracking.blocker && <Text as="p" variant="body-sm" tone="muted">Recorded blocker: {tracking.blocker}</Text>}
    {tracking.dependency_state !== 'unmapped' && <Text as="p" variant="meta" tone="muted">{dependencyLabels[tracking.dependency_state]}</Text>}
    {tracking.dependencies.length > 0 && <ul aria-label="Direct dependencies" className="pl-4 space-y-1">
      {tracking.dependencies.map(dep => <li key={dep.source.entry_id}><Text as="span" variant="meta" tone="muted"><SourceLink source={dep.source} /> · {dep.status ? statusLabels[dep.status] : 'Unknown status'}{dep.status === 'completed' && (dep.completion === 'verified' ? ' · Evidence verified' : ' · Completion unverified')}</Text></li>)}
    </ul>}
    {tracking.evidence && <Text as="p" variant="meta" tone="muted">Completion evidence: <SourceLink source={tracking.evidence} /></Text>}
  </div>;
}

function TaskRow({ task }: { task: TaskSummary }) {
  return (
    <Surface as="li" tone="panel" border="subtle" radius="card" padding="md" className="space-y-2">
      <Link to={task.href} className="block [overflow-wrap:anywhere]">
        <Text as="span" weight="medium" tone="brand">{task.outcome}{task.outcome_truncated ? "…" : ""}</Text>
      </Link>
      <div className="flex flex-wrap gap-x-3 gap-y-1">
        <Text as="span" variant="meta" tone="muted">
          {task.record_status === 'archived' ? 'Archived record' : 'Active record'}
        </Text>
        <Text as="span" variant="meta" tone="muted">
          {task.resident_assignment === 'assigned' ? 'Assigned to Integral' : 'Not assigned to Integral'}
        </Text>
        {task.due_date && <Text as="span" variant="meta" tone="muted">Due {task.due_date}</Text>}
      </div>
      {task.tracking && <TrackingDetails tracking={task.tracking} />}
      {task.assignment_readiness && (
        <Text as="p" variant="body-sm" tone="muted">{readinessLabels[task.assignment_readiness]}</Text>
      )}
    </Surface>
  );
}

/** The keyed child does not keep another workspace or principal's task rows. */
function ScopedTasks({ workspaceId }: { workspaceId: string }) {
  const [rows, setRows] = useState<TaskSummary[]>([]);
  const [creating, setCreating] = useState(false);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const request = useRef<AbortController | null>(null);

  const load = useCallback(async (after?: string) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError(false);
    if (!after) {
      setRows([]);
      setCursor(null);
    }
    try {
      const result = await tasksApi.list(workspaceId, after, controller.signal);
      if (controller.signal.aborted) return;
      if (result.workspace_id !== workspaceId) throw new Error('Task workspace changed');
      setRows(old => after ? [...old, ...result.items.filter(row =>
        !old.some(item => item.entry_id === row.entry_id))] : result.items);
      setCursor(result.next_cursor);
    } catch {
      if (controller.signal.aborted) return;
      setRows([]);
      setCursor(null);
      setError(true);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }, [workspaceId]);
  useEffect(() => {
    void load();
    return () => request.current?.abort();
  }, [load]);

  return (
    <section aria-label="Workspace tasks" className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Text as="p" variant="body-sm" tone="muted">
          Tasks declared by this workspace's Apps. Workflow, ownership and evidence are shown only where explicitly mapped. Open a task to update its canonical record.
          Assignment to Integral is not approval to execute.
        </Text>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => setCreating(true)} disabled={creating}>New task</Button>
          <Button size="sm" variant="secondary" onClick={() => void load()} disabled={loading}>Refresh</Button>
        </div>
      </div>
      {creating && <TaskCreateForm workspaceId={workspaceId}
        onCancel={() => setCreating(false)}
        onCreated={() => { setCreating(false); void load(); }} />}
      {error && <Text as="p" role="alert" tone="danger">Tasks could not be loaded. Refresh to try again.</Text>}
      {loading && <Text as="p" role="status" tone="muted">Loading tasks…</Text>}
      {!loading && !error && rows.length === 0 && !cursor && (
        <Text as="p" tone="muted">No visible declared tasks in this workspace.</Text>
      )}
      {rows.length > 0 && (
        <ul aria-label="Tasks" className="space-y-2">
          {rows.map(task => <TaskRow key={task.entry_id} task={task} />)}
        </ul>
      )}
      {cursor && !loading && (
        <Button variant="secondary" onClick={() => void load(cursor)}>Load more</Button>
      )}
    </section>
  );
}

export function TasksView() {
  const workspaceId = useScopeOptional()?.scope?.workspaceId;
  const principal = useAuthOptional()?.user?.id;
  if (!workspaceId || !principal) {
    return <Text as="p" tone="muted">Select a workspace to view tasks.</Text>;
  }
  return <ScopedTasks key={`${principal}:${workspaceId}`} workspaceId={workspaceId} />;
}
