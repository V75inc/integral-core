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
  revision: number;
  workspace_assistant?: ChatAgentIdentity & { persona?: string };
  profiles: Record<string, {
    draft: ProfileDraft;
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
const scope = (workspace: string) => ({ headers: { 'X-Integral-Scope': `ws:${workspace}` } });
export const connectionProfilesApi = {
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
