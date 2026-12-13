import apiClient from './client';
import type { ChatAgentIdentity } from './aiChat';
export type ProfileIcon = 'integral' | 'book' | 'search' | 'message';
export type Audience = 'public' | 'staff';
export interface ProfileAppearance { icon?: ProfileIcon; avatar?: string | null }
export interface ProfileDraft extends ProfileAppearance { key: string; audience?: Audience; name: string; description?: string; persona: string; tools: string[]; omissions: string[] }
export interface ProfileCapability {
  label: string; description: string; kind?: 'skill' | 'tool'; human_only?: boolean;
  source?: 'core' | 'app' | 'workspace'; app_id?: string; app_name?: string; skill_id?: string;
}
export interface ProfileSettings {
  public_capability_mode?: 'text_only' | 'profile_operations';
  public_web_chat_active?: boolean;
  revision: number;
  workspace_assistant?: ChatAgentIdentity & { persona?: string };
  profiles: Record<string, {
    draft: ProfileDraft;
    template?: { package: string; app_id: string; defaults: {
      key: string; revision: number; audience: Audience; requested_capabilities: Record<string, string[]>;
    } };
    published?: ProfileDraft & { version: number };
    /** Verified exact published version; absent does not mean ready. */
    service_identity_ready?: boolean;
    test?: { offered: string[]; withheld: string[]; real_actions: number; simulated_calls: number };
  }>;
  catalogue: Record<Audience, Record<string, ProfileCapability>>;
  connections: { id: string; label: string; audience: Audience; verification_path?: string; publish_assignable?: boolean }[];
  bindings: Record<string, string>;
  native_chat_profiles: string[];
  created_profile?: string;
}
export interface StaticReadCandidate {
  key: string; name: string; description: string; audience: 'public' | 'hybrid';
}
export interface StaticReadCandidatePage {
  state: 'candidates'; preview_only: true; live_activation_supported: false;
  profile_key: string; app_id: string; revision: number; published_version: number;
  candidates: StaticReadCandidate[];
}
export interface StaticReadReview {
  state: 'review_required'; preview_only: true; live_activation_supported: false;
  profile_key: string; app_id: string; revision: number; review_fingerprint: string;
  selected_reads: (StaticReadCandidate & { text: string; kind: 'read' })[];
}
export interface StaticReadResult {
  state: 'preview_complete'; preview_only: true; live_activation_supported: false;
  outputs: Record<string, { text: string }>;
}
export type ReviewMode = 'off' | 'review' | 'standing';
export interface PermissionChange {
  app_id: string; source_fingerprint: string; modes: Record<string, ReviewMode>; within_skill: Record<string, string>;
}
export interface CapabilitySettings {
  private_permissions?: boolean;
  permission_status?: 'unissued' | 'current' | 'stale' | 'disabled';
  within_skill: Record<string, string>;
  profile_name: string; profile_key: string; app_id: string; revision: number; published_version: number;
  source_fingerprint: string; state: 'unset' | 'saved' | 'stale'; activation_supported: false;
  candidates: {
    key: string; name: string; audience: 'internal' | 'public' | 'hybrid'; dependencies: string[];
    type: 'literal' | 'read' | 'direct' | 'staged' | 'skill' | 'query'; mode: ReviewMode; text?: string; origin?: 'registered';
  }[];
}
export type PublicAppDeclarations = Pick<CapabilitySettings, 'app_id' | 'revision' | 'activation_supported'> & {
  candidates: Omit<CapabilitySettings['candidates'][number], 'text' | 'mode'>[];
};
const scope = (workspace: string) => ({ headers: { 'X-Integral-Scope': `ws:${workspace}` } });
export const connectionProfilesApi = {
  publicAppDeclarations: (workspace: string, revision: number, appId: string, signal: AbortSignal) =>
    apiClient.post<PublicAppDeclarations>('/workspace/agent-profiles/public-app-declarations',
      { expected_revision: revision, app_id: appId }, { ...scope(workspace), signal }).then(r => r.data),
  capabilitySettings: (workspace: string, revision: number, key: string, appId: string, signal: AbortSignal) =>
    apiClient.post<CapabilitySettings>('/workspace/agent-profiles/capability-settings',
      { expected_revision: revision, key, app_id: appId }, { ...scope(workspace), signal }).then(r => r.data),
  savePermissions: (workspace: string, key: string, revision: number, requestId: string, changes: PermissionChange[]) =>
    apiClient.put<{ revision: number; scope: 'private_profile' | 'profile_operations'; live_activation_supported: boolean }>(
      '/workspace/agent-profiles/permissions',
      { key, expected_revision: revision, request_id: requestId, changes }, scope(workspace)).then(r => r.data),
  saveCapabilitySettings: (workspace: string, page: CapabilitySettings, modes: Record<string, ReviewMode>, within_skill: Record<string, string>) =>
    apiClient.put<ProfileSettings>('/workspace/agent-profiles/capability-settings', {
      expected_revision: page.revision, key: page.profile_key, app_id: page.app_id,
      source_fingerprint: page.source_fingerprint, modes, within_skill,
    }, scope(workspace)).then(r => r.data),
  // Ordinary scoped App list; server independently checks current App administration
  // and signed content for one chosen App before giving any private candidates.
  staticReadApps: (workspace: string, cursor: string | undefined, signal: AbortSignal) =>
    apiClient.get<{ apps: { id: string; name: string }[]; next_cursor?: string }>('/apps',
      { ...scope(workspace), params: { limit: 100, cursor }, signal }).then(r => r.data),
  staticReadCandidates: (workspace: string, revision: number, key: string, appId: string, signal: AbortSignal) =>
    apiClient.post<StaticReadCandidatePage>('/workspace/agent-profiles/installed-static-read-candidates',
      { expected_revision: revision, key, app_id: appId }, { ...scope(workspace), signal }).then(r => r.data),
  reviewStaticReads: (workspace: string, revision: number, key: string, appId: string, selected: string[], signal: AbortSignal) =>
    apiClient.post<StaticReadReview>('/workspace/agent-profiles/installed-static-read-preview',
      { expected_revision: revision, key, app_id: appId, selected_keys: selected }, { ...scope(workspace), signal }).then(r => r.data),
  runStaticReads: (workspace: string, revision: number, key: string, appId: string, selected: string[], fingerprint: string, signal: AbortSignal) =>
    apiClient.post<StaticReadResult>('/workspace/agent-profiles/installed-static-read-preview',
      { expected_revision: revision, key, app_id: appId, selected_keys: selected, review_fingerprint: fingerprint }, { ...scope(workspace), signal }).then(r => r.data),
  get: (workspace: string) => apiClient.get<ProfileSettings>('/workspace/agent-profiles', scope(workspace)).then(r => r.data),
  renameWorkspaceAssistant: (workspace: string, revision: number, name: string, settings?: ProfileAppearance & { persona?: string }) =>
    apiClient.put<ProfileSettings>('/workspace/agent-profiles/workspace-assistant', { expected_revision: revision, name, ...settings }, scope(workspace)).then(r => r.data),
  create: (workspace: string, revision: number, { key: _key, ...draft }: ProfileDraft) =>
    apiClient.post<ProfileSettings>('/workspace/agent-profiles', { expected_revision: revision, ...draft }, scope(workspace)).then(r => r.data),
  save: (workspace: string, revision: number, draft: ProfileDraft) =>
    apiClient.put<ProfileSettings>('/workspace/agent-profiles/draft', { expected_revision: revision, key: draft.key, draft }, scope(workspace)).then(r => r.data),
  setNativeChatProfiles: (workspace: string, revision: number, profiles: string[]) =>
    apiClient.put<ProfileSettings>('/workspace/agent-profiles/native-chat', { expected_revision: revision, profiles }, scope(workspace)).then(r => r.data),
  publish: (workspace: string, revision: number, key: string, offerInChat: boolean, connectionIds: string[]) =>
    apiClient.post<ProfileSettings>('/workspace/agent-profiles/publish', {
      expected_revision: revision, key, offer_in_workspace_chat: offerInChat, connection_ids: connectionIds,
    }, scope(workspace)).then(r => r.data),
  action: (workspace: string, revision: number, key: string, action: 'test' | 'publish' | 'bind', connection_id?: string) => apiClient.post<ProfileSettings>(`/workspace/agent-profiles/${action}`, { expected_revision: revision, key, ...(connection_id ? { connection_id } : {}) }, scope(workspace)).then(r => r.data),
};
