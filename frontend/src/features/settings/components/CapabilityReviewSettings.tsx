import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  connectionProfilesApi as api, type PermissionChange, type CapabilitySettings, type ProfileSettings, type PublicAppDeclarations, type ReviewMode,
} from '../../../api/connectionProfiles';
import { Button } from '../../../components/ui/Button';
import { ChevronRight } from 'lucide-react';
import { Input, Select, StatusBadge, Text } from '../../../ui';

type Props = {
  workspaceId: string; profileKey: string; revision: number; publishedVersion?: number; webChatActive?: boolean;
  audience?: "public" | "staff";
  onEditing?: (editing: boolean) => void;
  onUpdate: (next: ProfileSettings) => void;
};

export function CapabilityReviewSettings(props: Props) {
  const { workspaceId, profileKey, revision, publishedVersion } = props;
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<Map<string, PermissionChange & { invalid: boolean }>>(new Map());
  const [error, setError] = useState('');
  const [editing, setEditing] = useState('');
  const [search, setSearch] = useState('');
  const term = search.trim().toLocaleLowerCase();
  const catalogue = useQuery({
    queryKey: ['profile-app-index', workspaceId, profileKey, revision, publishedVersion, props.audience],
    queryFn: async ({ signal }) => {
      const groups: {name: string; page: CapabilitySettings | PublicAppDeclarations}[] = [];
      if (props.audience === 'staff' && publishedVersion === undefined) return {groups, unavailable: 0};
      const seen = new Set<string>();
      let cursor: string | undefined;
      let unavailable = 0;
      do {
        const apps = await api.staticReadApps(workspaceId, cursor, signal);
        if (signal.aborted) throw new Error('Cancelled');
        const pending = apps.apps.filter(app => !seen.has(app.id) && seen.add(app.id));
        for (let i = 0; i < pending.length; i += 4) {
          const results = await Promise.all(pending.slice(i, i + 4).map(async app => {
            try {
              if (publishedVersion === undefined) {
                const page = await api.publicAppDeclarations(workspaceId, revision, app.id, signal);
                if (page.app_id !== app.id || page.revision !== revision || page.activation_supported !== false ||
                    'source_fingerprint' in page || !page.candidates.every(row => ['public', 'hybrid'].includes(row.audience))) {
                  throw new Error('Unavailable');
                }
                return {name: app.name, page};
              }
              const page = await api.capabilitySettings(workspaceId, revision, profileKey, app.id, signal);
              if (!page.profile_name || page.profile_key !== profileKey || page.revision !== revision ||
                  page.app_id !== app.id || page.published_version !== publishedVersion ||
                  page.activation_supported !== false || !/^[a-f0-9]{64}$/.test(page.source_fingerprint) ||
                  !page.candidates.every(row => (props.audience === 'staff' ? ['internal','hybrid'] : ['public','hybrid']).includes(row.audience) &&
                    ['off','review','standing'].includes(row.mode))) throw new Error('Unavailable');
              return { name: app.name, page };
            } catch {
              if (signal.aborted) throw new Error('Cancelled');
              unavailable++;
              return null;
            }
          }));
          for (const result of results) if (result) groups.push(result);
        }
        if (apps.next_cursor && (!pending.length || apps.next_cursor === cursor)) throw new Error('Invalid page');
        cursor = apps.next_cursor;
      } while (cursor);
      return { groups: groups.sort((a,b) => a.name.localeCompare(b.name)), unavailable };
    },
    retry: false, staleTime: 0, refetchOnWindowFocus: false,
  });
  const groups = catalogue.data?.groups ?? [];
  const count = groups.reduce((total, group) => total + group.page.candidates.length, 0);
  const matches = new Set(groups.filter(({name,page}) =>
    [name, ...page.candidates.map(row => row.name)].some(value => value.toLocaleLowerCase().includes(term))));
  const managed = groups.some(({page}) => 'private_permissions' in page && page.private_permissions === true);
  const hasProfileOperations = groups.some(({page}) => page.candidates.some(row => row.origin === "registered"));
  const edits = [...pending.values()];
  function stage(id: string, change?: PermissionChange & {invalid: boolean}) {
    const next = new Map(pending);
    if (change) next.set(id, change);
    else next.delete(id);
    setPending(next);
    setError('');
    props.onEditing?.(next.size > 0);
  }
  async function saveAll() {
    if (!managed || busy || !edits.length || edits.some(e => e.invalid)) return;
    setBusy(true);
    setError('');
    try {
      const changes = edits.map(({app_id, source_fingerprint, modes, within_skill}) =>
        ({app_id, source_fingerprint, modes, within_skill}));
      const result = await api.savePermissions(workspaceId, profileKey, revision, crypto.randomUUID(), changes);
      const validScope = (result.scope === 'private_profile' && result.live_activation_supported === false) ||
        (result.scope === 'profile_operations' && result.live_activation_supported === true);
      if (result.revision <= revision || !validScope) {
        throw new Error('Permission state unavailable');
      }
      const next = await api.get(workspaceId);
      if (next.revision !== result.revision || next.profiles[profileKey]?.published?.version !== publishedVersion) {
        throw new Error('Concurrent update');
      }
      setPending(new Map());
      props.onEditing?.(false);
      props.onUpdate(next);
    } catch (e) {
      const failure = e as {response?: {status?: number; data?: {message?: string}}};
      const reason = failure.response?.data?.message;
      setError([400, 403].includes(failure.response?.status ?? 0) && typeof reason === 'string'
        ? reason : 'Could not verify the save. Reload to check effective permissions.');
    } finally { setBusy(false); }
  }
  const active = groups.find(group => group.page.app_id === editing);
  return <details open className="rounded-[var(--radius-card)] border border-[var(--border-subtle)] px-3 py-2">
    <summary className="cursor-pointer text-sm font-medium">
      Installed apps ({catalogue.isPending ? '…' : catalogue.isError ? 'unavailable' : groups.length})
    </summary>
    <div className="mt-3 flex flex-col gap-3">
      {catalogue.isPending ? <Text as="p" role="status">Checking eligible App declarations…</Text>
        : catalogue.isError ? <Text as="p" role="alert">Unable to load the workspace Apps.</Text>
        : <>
          {!!catalogue.data.unavailable && <Text as="p" role="alert">
            Some Apps could not be verified. Check App administration and signed installations.
          </Text>}
          {!count && !catalogue.data.unavailable && <Text as="p" role="status">{props.audience === 'staff' && publishedVersion === undefined ? 'Publish this profile to inspect its App permissions.' : 'No eligible tools or skills.'}</Text>}
          {props.webChatActive && <Text as="p" variant="body-sm" tone="muted">Web Chat is active. Permission changes apply to subsequent calls and invalidate stale execution.</Text>}
          {!!groups.length && <>
            {count > 0 && <Text as="p" variant="body-sm" tone="muted">
              {count} {count === 1 ? 'capability' : 'capabilities'} · {publishedVersion === undefined
                ? 'Preview only. Editing requires a current published profile with a verified identity.'
                : hasProfileOperations && managed ? 'Configured App tools and skills can run after you save permissions.' : managed ? 'Private permissions only. Visitor execution is unavailable.' : 'Settings only. Visitor execution is unavailable.'}
            </Text>}
            {groups.length > 1 && <Input type="search" aria-label="Find an app, skill or tool"
              placeholder="Find an app, skill or tool" value={search} onChange={event => setSearch(event.target.value)} />}
            {active && <Text as="p" role="status" variant="body-sm">Save or reset changes in {active.name} before editing another app.</Text>}
            {!matches.size && <Text as="p" role="status">No matches. Clear the search to see every app.</Text>}
            <div className="flex min-w-0 flex-col gap-2">
              {groups.map(group => {
                const {name,page} = group;
                const skills = page.candidates.filter(row => row.type === 'skill').length;
                const tools = page.candidates.length - skills;
                const settings = 'source_fingerprint' in page ? page : undefined;
                const auto = settings?.candidates.filter(row => row.mode === 'standing').length ?? 0;
                const review = settings?.candidates.filter(row => row.mode === 'review').length ?? 0;
                const summary = [auto && auto + ' automatic', review && review + ' review',
                  page.candidates.length - auto - review > 0 && (page.candidates.length - auto - review) + ' off'].filter(Boolean).join(' · ');
                const current = editing === page.app_id || pending.has(page.app_id);
                return <section key={JSON.stringify([page.app_id, revision, settings?.source_fingerprint])}
                  aria-label={name} hidden={!current && !matches.has(group)}>
                  <details open={groups.length === 1} className="group/app rounded-lg border border-[var(--border-subtle)]">
                    <summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg px-3 py-3 focus-visible:outline focus-visible:outline-[var(--focus-ring-color)] [&::-webkit-details-marker]:hidden">
                      <ChevronRight aria-hidden="true" className="size-4 shrink-0 group-open/app:rotate-90" />
                      <span className="flex min-w-0 flex-1 flex-col [overflow-wrap:anywhere]">
                        <Text weight="semibold">{name}</Text>
                        <Text variant="meta" tone="muted">{skills} {skills === 1 ? 'skill' : 'skills'} · {tools} {tools === 1 ? 'tool' : 'tools'}</Text>
                      </span>
                      <StatusBadge tone={current || settings?.state === 'stale' ? 'warn' : 'neutral'}>
                        {!page.candidates.length ? 'No eligible capabilities' : !settings ? 'Preview' : current ? 'Unsaved'
                          : settings?.permission_status === 'disabled' ? 'Disabled'
                          : settings?.permission_status === 'stale' || settings?.state === 'stale' ? 'Check changes'
                          : settings?.permission_status === 'unissued' && settings.state === 'saved' ? 'Review only' : summary}
                      </StatusBadge>
                    </summary>
                    <div className="flex min-w-0 flex-col gap-3 border-t border-[var(--border-subtle)] p-3 [overflow-wrap:anywhere]">
                      {!page.candidates.length
                        ? <Text as="p" variant="body-sm" tone="muted">This version of {name} has no eligible tools or skills for this profile.</Text>
                        : settings ? <Rules page={settings} workspaceId={workspaceId} busy={busy || settings.permission_status === 'disabled' || (!!editing && !current)}
                        included={pending.has(page.app_id)} stageChange={settings.private_permissions ? change => stage(page.app_id, change) : undefined}
                        setBusy={setBusy} onEdit={id => { setEditing(id); props.onEditing?.(!!id); }}
                        onUpdate={next => { setEditing(''); props.onEditing?.(false); props.onUpdate(next); }} />
                        : page.candidates.map(row => <div key={row.key}>
                          <Text as="p" weight="medium">{row.name}</Text>
                          <Text as="p" variant="meta" tone="muted">
                            {row.audience === 'hybrid' ? 'Hybrid' : row.audience === 'internal' ? 'Internal' : 'Public'} · {row.type === 'skill' ? 'Skill' : 'Tool'}
                            {!!row.dependencies.length && ' · Requires ' + row.dependencies.map(key =>
                              page.candidates.find(candidate => candidate.key === key)?.name ?? key).join(', ')}
                          </Text>
                        </div>)}
                    </div>
                  </details>
                </section>;
              })}
            </div>
            {managed && edits.length > 0 && <div className="flex flex-col gap-2 border-t border-[var(--border-subtle)] pt-3">
              <Text variant="body-sm">Changed apps · {groups.filter(({page}) => pending.has(page.app_id)).map(g => g.name).join(', ')}</Text>
              <Button variant="primary" disabled={busy || edits.some(e => e.invalid)} onClick={() => void saveAll()}>
                {busy ? 'Saving…' : 'Save permissions'}
              </Button>
              {!!error && <Text as="p" role="alert">{error}</Text>}
            </div>}
          </>}
        </>}
    </div>
  </details>;
}

type Row = CapabilitySettings['candidates'][number];
type Modes = Record<string, ReviewMode>;

// Propose the smallest explicit set of changes to the required operations.
// A skill can never substitute another operation or override staged review.
function requiredChanges(skill: Row, rows: Map<string, Row>, modes: Modes) {
  const level = modes[skill.key];
  if (level === 'off' || skill.type !== 'skill') return [];
  const pending = [...skill.dependencies];
  const seen = new Set<string>();
  const changes: Row[] = [];
  while (pending.length) {
    const key = pending.pop()!;
    if (seen.has(key)) continue;
    seen.add(key);
    const row = rows.get(key);
    if (!row || (level === 'standing' && row.type === 'staged')) return null;
    pending.push(...row.dependencies);
    if (modes[key] === 'off' || (level === 'standing' && modes[key] !== 'standing')) changes.push(row);
  }
  return changes;
}

function Rules({page, workspaceId, onUpdate, busy, setBusy, onEdit, included, stageChange}: {
  included: boolean;
  stageChange?: (change?: PermissionChange & {invalid: boolean}) => void;
  onEdit: (id: string) => void;
  page: CapabilitySettings; workspaceId: string; onUpdate: Props['onUpdate'];
  busy: boolean; setBusy: (busy: boolean) => void;
}) {
  const [modes, setModes] = useState<Record<string, ReviewMode>>(
    () => Object.fromEntries(page.candidates.map(row => [row.key, row.mode])),
  );
  const [within, setWithin] = useState<Record<string, string>>(() => page.within_skill);
  const [failed, setFailed] = useState(false);
  const rows = new Map(page.candidates.map(row => [row.key, row]));
  const proposals = page.candidates.map(skill => ({
    skill, changes: requiredChanges(skill, rows, modes),
  })).filter(({changes}) => !changes || changes.length);
  function invalidSelection(modes: Modes, within: Record<string,string>) {
    return page.candidates.some(row => page.private_permissions && row.type !== 'literal' && row.origin !== 'registered' && modes[row.key] === 'standing') ||
    Object.entries(within).some(([child, parent]) =>
    modes[child] === 'off' || modes[parent] === 'off' || !rows.get(parent)?.dependencies.includes(child)) ||
    page.candidates.some(row => modes[row.key] !== 'off' &&
    row.dependencies.some(key => (within[key] && within[key] !== row.key) || !modes[key] || modes[key] === 'off' ||
      (modes[row.key] === 'standing' && modes[key] !== 'standing')));
  }
  const invalid = invalidSelection(modes, within);
  const changed = page.candidates.some(row => modes[row.key] !== row.mode || within[row.key] !== page.within_skill[row.key]);
  function edit(next: Modes, scopes: Record<string,string>) {
    const dirty = page.candidates.some(row => next[row.key] !== row.mode || scopes[row.key] !== page.within_skill[row.key]);
    if (stageChange) stageChange(dirty ? {app_id: page.app_id, source_fingerprint: page.source_fingerprint,
      modes: next, within_skill: scopes, invalid: invalidSelection(next, scopes)} : undefined);
    else onEdit(dirty ? page.app_id : '');
    setFailed(false);
    setWithin(scopes);
    setModes(next);
  }
  async function save() {
    setBusy(true); setFailed(false);
    try {
      const next = await api.saveCapabilitySettings(workspaceId, page, modes, within);
      if (next.revision !== page.revision + 1 ||
          next.profiles[page.profile_key]?.published?.version !== page.published_version) {
        throw new Error('Settings changed');
      }
      onUpdate(next);
    } catch { setFailed(true); } finally { setBusy(false); }
  }
  // Nest an exclusive dependency only once. Shared tools retain an independent row.
  const children = new Map<string, Row[]>();
  const nested = new Set<string>();
  for (const row of page.candidates) {
    const parents = page.candidates.filter(parent => parent.dependencies.includes(row.key));
    if (parents.length === 1) {
      const key = parents[0].key;
      children.set(key, [...(children.get(key) ?? []), row]);
      nested.add(row.key);
    }
  }
  const ordered: Row[] = [];
  function append(row: Row) {
    if (ordered.includes(row)) return;
    ordered.push(row);
    children.get(row.key)?.forEach(append);
  }
  page.candidates.filter(row => !nested.has(row.key)).forEach(append);
  page.candidates.forEach(append);
  return <>
    {page.permission_status === 'current' && <Text as="p" variant="body-sm">Current profile permissions. Automatic operations execute within their declared scope; review-required operations await an authorized decision.</Text>}
    {page.permission_status === 'disabled' && <Text as="p" role="alert">Private permissions disabled.</Text>}
    {page.permission_status === 'stale' && <Text as="p" role="alert">Authorization changed. Review these settings before use.</Text>}
    {page.permission_status === 'unissued' && page.state === 'saved' && <Text as="p" variant="body-sm">Previous choices are review only. Check each permission before authorizing.</Text>}
    {page.state === 'stale' && <Text as="p" role="alert">The app or profile changed. Previous rules are inactive.</Text>}
    {ordered.map(row => <div key={row.key} className={nested.has(row.key) ? 'ml-2 border-l-2 border-[var(--border-subtle)] pl-3' : ''}>
      <div className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,13rem)]">
        <div className="min-w-0">
          <Text as="p" variant="meta" tone="muted">
            {row.audience === 'hybrid' ? 'Hybrid' : row.audience === 'internal' ? 'Internal' : 'Public'} · {row.type === 'literal' ? 'Fixed information'
              : row.type === 'skill' ? 'Skill' : (row.type === 'read' || row.type === 'query') ? 'Read tool' : 'Action tool'}
          </Text>
          <Text as="p" weight="medium">{row.name}</Text>
          {row.text && <Text as="p" className="whitespace-pre-wrap [overflow-wrap:anywhere]">{row.text}</Text>}
          {!!row.dependencies.length && <Text as="p" variant="meta" tone="muted">Requires {row.dependencies.map(key => rows.get(key)?.name ?? key).join(', ')}</Text>}
          {page.private_permissions && row.type !== 'literal' && row.origin !== 'registered' &&
            <Text as="p" variant="body-sm">Review only. This app has no registered export for this capability.</Text>}
          {row.type === 'staged' && <Text as="p" variant="body-sm">The app requires human review.</Text>}
        </div>
        <label className="flex min-w-0 flex-col gap-1">
          <Text variant="meta" tone="muted">Permission</Text>
          <Select aria-label={`Permission for ${row.name}`} value={modes[row.key]} disabled={busy}
            onChange={event => {
              const next = {...modes, [row.key]: event.target.value as ReviewMode};
              const scopes = {...within};
              // Withdrawing a skill never promotes its dependencies to standalone.
              const pending = next[row.key] === 'off' ? [row.key] : [];
              while (pending.length) {
                const removed = pending.pop()!;
                delete scopes[removed];
                for (const key of Object.keys(scopes)) {
                  if (scopes[key] === removed) {
                    next[key] = 'off';
                    pending.push(key);
                  }
                }
              }
              edit(next, scopes);
            }}>
            <option value="off">Off</option><option value="review">Require review</option>
            <option value="standing" disabled={row.type === 'staged' || (page.private_permissions && row.type !== 'literal' && row.origin !== 'registered')}>Allow automatically</option>
          </Select>
        </label>
      </div>
      {modes[row.key] !== 'off' && page.candidates.some(parent => parent.dependencies.includes(row.key)) &&
        <label className="mt-2 flex min-w-0 flex-col gap-1">
          <Text variant="meta" tone="muted">
            Scope{within[row.key] && ' · ' + rows.get(within[row.key])?.name}
          </Text>
          <Select aria-label={`Scope for ${row.name}`} disabled={busy} value={within[row.key] ?? ''}
            onChange={event => {
              const next = {...within};
              if (event.target.value) next[row.key] = event.target.value;
              else delete next[row.key];
              edit(modes, next);
            }}>
            <option value="">Also available on its own</option>
            {page.candidates.filter(parent => parent.dependencies.includes(row.key)).map(parent =>
              <option key={parent.key} value={parent.key} disabled={modes[parent.key] === 'off'}>
                {nested.has(row.key) ? 'Only within this skill' : 'Only within ' + parent.name}
              </option>)}
          </Select>
        </label>}
    </div>)}
    {proposals.map(({skill, changes}) =>
      changes ? <div key={skill.key} className="flex flex-col gap-2">
        <Text as="p" variant="body-sm">
          {skill.name} needs these changes before saving. {changes.map(row => row.name).join(', ')}
          {' → '}{modes[skill.key] === 'standing' ? 'Allow automatically' : 'Require review'}.
          New dependencies will run only inside the skill that requires them. Existing standalone access stays unchanged.
        </Text>
        <Button variant="secondary" size="sm" disabled={busy} onClick={() => {
          const next = {...within};
          for (const row of changes) {
            if (modes[row.key] !== 'off') continue;
            const parent = [skill, ...changes].find(item => item.dependencies.includes(row.key));
            if (parent) next[row.key] = parent.key;
          }
          edit({ ...modes, ...Object.fromEntries(changes.map(row => [row.key, modes[skill.key]])) }, next);
        }}>Apply requirements for {skill.name}</Button>
      </div> : <Text key={skill.key} as="p" role="alert">
        {skill.name} requires a capability unavailable in this mode. Choose Require review or Off.
      </Text>)}
    {invalid && <Text as="p" role="alert">Check required tools and their scopes. Automatic use requires automatic dependencies within this skill.</Text>}
    <div className="flex flex-wrap items-center justify-end gap-2 border-t border-[var(--border-subtle)] pt-2">
    {page.candidates.some(row => modes[row.key] !== 'off') &&
      <Button variant="ghost" size="sm" disabled={busy} onClick={() => {
        edit(Object.fromEntries(page.candidates.map(row => [row.key, 'off'])), {});
      }}>Set all to Off</Button>}
    {(changed || included) && !busy && <Button variant="ghost" size="sm" onClick={() => {
      setModes(Object.fromEntries(page.candidates.map(row => [row.key, row.mode])));
      setWithin(page.within_skill); setFailed(false); if (stageChange) stageChange(); else onEdit('');
    }}>Reset edits</Button>}
    {stageChange && !included && !changed && !invalid && page.state === 'saved' && page.permission_status !== 'current' &&
      <Button size="sm" variant="secondary" disabled={busy} onClick={() => stageChange({app_id: page.app_id,
        source_fingerprint: page.source_fingerprint, modes, within_skill: within, invalid})}>Include reviewed settings</Button>}
    {!stageChange && <Button size="sm" variant="secondary" disabled={busy || invalid || !changed} onClick={() => void save()}>
      {busy ? 'Saving…' : 'Save review rules'}
    </Button>}
    </div>
    {failed && <Text as="p" role="alert">Save could not be verified. Reload the profile to check the current rules.</Text>}
  </>;
}
