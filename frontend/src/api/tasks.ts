import apiClient from './client';

export type TaskStatus = 'proposed' | 'open' | 'in_progress' | 'blocked' | 'completed' | 'cancelled';
export interface TaskSource {
  entry_id: string;
  title: string;
  href: string;
  revision: number;
}
export type TaskCompletion = 'not_claimed' | 'unverified' | 'verified';
export interface TaskTracking {
  status: TaskStatus | null;
  owner_state: 'unmapped' | 'unset' | 'unavailable' | 'linked';
  owner: TaskSource | null;
  project_state: 'unmapped' | 'unset' | 'unavailable' | 'linked';
  project: TaskSource | null;
  blocker: string | null;
  dependency_state: 'unmapped' | 'none' | 'clear' | 'blocked' | 'unknown';
  dependencies: { source: TaskSource; status: TaskStatus | null; completion: TaskCompletion }[];
  completion: TaskCompletion;
  evidence: TaskSource | null;
}
export interface TaskSummary {
  entry_id: string;
  outcome: string;
  outcome_truncated: boolean;
  href: string;
  record_status: 'active' | 'archived';
  due_date: string | null;
  resident_assignment: 'assigned' | 'withdrawn';
  assignment_readiness: 'paused' | 'needs_reassignment' | 'needs_task_setup' | 'awaiting_execution_policy' | null;
  tracking?: TaskTracking | null;
  revision?: number | null;
}

export interface TaskPage {
  workspace_id: string;
  items: TaskSummary[];
  next_cursor: string | null;
}

/** Workspace-bound native task visibility and explicit user authorship. */
export const tasksApi = {
  list: (workspaceId: string, cursor?: string, signal?: AbortSignal) =>
    apiClient.get<TaskPage>('/tasks', {
      headers: { 'X-Integral-Scope': `ws:${workspaceId}` },
      params: cursor ? { cursor } : {},
      signal,
    }).then(response => response.data),
  destinations: (workspaceId: string, signal?: AbortSignal) =>
    apiClient.get<TaskDestinationPage>('/tasks/destinations', {
      headers: { 'X-Integral-Scope': `ws:${workspaceId}` }, signal,
    }).then(response => response.data),
  create: (workspaceId: string, draft: TaskDraft, signal?: AbortSignal) =>
    apiClient.post<{ entry: { id: string }; message: string }>('/tasks', draft, {
      headers: { 'X-Integral-Scope': `ws:${workspaceId}` }, signal,
    }).then(response => response.data),
};

export interface TaskDestination {
  track_id: string;
  track_title: string;
  entry_type_id: string;
  entry_type_name: string;
  due_date_mapped: boolean;
  outcome_max_length: number;
  initial_status?: TaskStatus | null;
}

export interface TaskDraft {
  track_id: string;
  entry_type_id: string;
  outcome: string;
  due_date?: string;
  notes?: string;
}

export interface TaskDestinationPage {
  workspace_id: string;
  items: TaskDestination[];
  truncated: boolean;
}
