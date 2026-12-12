import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  connectionProfilesApi as api,
  type StaticReadReview,
  type StaticReadResult,
} from '../../../api/connectionProfiles';
import { Button } from '../../../components/ui/Button';
import { Select, Text } from '../../../ui';

const exactKeys = (left: string[], right: string[]) =>
  left.length === right.length && new Set(left).size === left.length &&
  left.every(key => right.includes(key));

/** Explicit private owner review; never modifies profile capabilities or publishes a channel. */
export function PrivateStaticReadPreview({ workspaceId, profileKey, revision, publishedVersion }: {
  workspaceId: string; profileKey: string; revision: number; publishedVersion: number;
}) {
  const [opened, setOpened] = useState(false);
  const [cursor, setCursor] = useState<string>();
  const [appId, setAppId] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [review, setReview] = useState<StaticReadReview | null>(null);
  const [result, setResult] = useState<StaticReadResult | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController | null>(null);
  useEffect(() => () => pending.current?.abort(), []);

  const apps = useQuery({
    queryKey: ['private-static-read-apps', workspaceId, profileKey, revision, cursor],
    queryFn: ({ signal }) => api.staticReadApps(workspaceId, cursor, signal),
    enabled: opened, retry: false, staleTime: 0,
  });
  const candidates = useQuery({
    queryKey: ['private-static-read-candidates', workspaceId, profileKey, revision, appId],
    queryFn: async ({ signal }) => {
      const response = await api.staticReadCandidates(workspaceId, revision, profileKey, appId, signal);
      if (response.state !== 'candidates' || response.preview_only !== true ||
          response.live_activation_supported !== false || response.app_id !== appId ||
          response.profile_key !== profileKey || response.revision !== revision ||
          response.published_version !== publishedVersion ||
          !response.candidates.every(item => item.audience === 'public' || item.audience === 'hybrid')) {
        throw new Error('Current private candidate review unavailable');
      }
      return response.candidates;
    },
    enabled: opened && Boolean(appId), retry: false, staleTime: 0,
  });

  function resetSelection() {
    setSelected([]); setReview(null); setResult(null); setError('');
  }

  async function act(run: boolean) {
    if (busy || pending.current || !appId || !selected.length || (run && !review)) return;
    setBusy(true); setError(''); setResult(null);
    const controller = new AbortController();
    pending.current = controller;
    try {
      if (run && review) {
        const response = await api.runStaticReads(
          workspaceId, revision, profileKey, appId, selected, review.review_fingerprint, controller.signal,
        );
        if (response.state !== 'preview_complete' || response.preview_only !== true ||
            response.live_activation_supported !== false || !exactKeys(Object.keys(response.outputs), selected)) {
          throw new Error('Private preview result unavailable');
        }
        if (!controller.signal.aborted) setResult(response);
      } else {
        setReview(null);
        const response = await api.reviewStaticReads(workspaceId, revision, profileKey, appId, selected, controller.signal);
        if (response.state !== 'review_required' || response.preview_only !== true ||
            response.live_activation_supported !== false || response.profile_key !== profileKey ||
            response.revision !== revision || response.app_id !== appId ||
            !/^[a-f0-9]{64}$/.test(response.review_fingerprint) ||
            !response.selected_reads.every(item => item.audience === 'public' || item.audience === 'hybrid') ||
            !exactKeys(response.selected_reads.map(item => item.key), selected)) {
          throw new Error('Private review unavailable');
        }
        if (!controller.signal.aborted) setReview(response);
      }
    } catch {
      if (!controller.signal.aborted) {
        setReview(null); setResult(null);
        setError('Private review is unavailable. Reload the current profile and App before reviewing again.');
      }
    } finally {
      if (!controller.signal.aborted) setBusy(false);
      if (pending.current === controller) pending.current = null;
    }
  }

  return <section className="flex min-w-0 flex-col gap-3" aria-label="Private App literal read preview">
    <Text as="h4" weight="semibold">Private App information preview</Text>
    <Text as="p" variant="body-sm" tone="muted">
      Review signed, fixed Public or Hybrid App text for published version {publishedVersion}.
      This is a private owner preview, not a live public tool, standing grant, or channel activation.
    </Text>
    {!opened ? <Button variant="secondary" onClick={() => setOpened(true)}>Browse private App information</Button> : <>
      {apps.isPending ? <Text as="p">Loading Apps…</Text>
        : apps.isError ? <Text as="p" role="alert">Apps are unavailable for this workspace.</Text>
        : <>
          <Select aria-label="App for private preview" value={appId} disabled={busy}
            onChange={e => { resetSelection(); setAppId(e.target.value); }}>
            <option value="">Choose an App</option>
            {apps.data?.apps.map(app => <option key={app.id} value={app.id}>{app.name}</option>)}
          </Select>
          {apps.data?.next_cursor && <Button size="sm" variant="secondary" disabled={busy}
            onClick={() => { resetSelection(); setAppId(''); setCursor(apps.data?.next_cursor); }}>Next App page</Button>}
          {cursor && <Button size="sm" variant="ghost" disabled={busy}
            onClick={() => { resetSelection(); setAppId(''); setCursor(undefined); }}>First App page</Button>}
        </>}
      {appId && (candidates.isPending ? <Text as="p">Checking current signed App information…</Text>
        : candidates.isError ? <Text as="p" role="alert">No private preview candidates could be verified for this App.</Text>
        : <>
          {!candidates.data?.length && <Text as="p" tone="muted">No eligible literal reads in this App.</Text>}
          {candidates.data?.map(item => <label key={item.key} className="flex items-start gap-2">
            <input type="checkbox" aria-label={item.name} checked={selected.includes(item.key)}
              disabled={busy || (!selected.includes(item.key) && selected.length >= 8)}
              onChange={e => {
                setReview(null); setResult(null); setError('');
                setSelected(old => e.target.checked ? [...old, item.key] : old.filter(key => key !== item.key));
              }} />
            <span><Text as="span" weight="medium">{item.name}</Text>{' '}
              <Text as="span" tone="muted">({item.audience}) · {item.description}</Text></span>
          </label>)}
          <Button variant="secondary" disabled={busy || !selected.length}
            onClick={() => void act(false)}>Review selected literal text</Button>
        </>)}
      {review && <div className="flex min-w-0 flex-col gap-2">
        <Text as="h5" weight="semibold">Exact text for private review</Text>
        {review.selected_reads.map(item => <div key={item.key}>
          <Text as="p" weight="medium">{item.name}</Text>
          <Text as="p" className="whitespace-pre-wrap [overflow-wrap:anywhere]">{item.text}</Text>
        </div>)}
        <Button variant="secondary" disabled={busy} onClick={() => void act(true)}>Run private preview</Button>
      </div>}
      {result && <div className="flex min-w-0 flex-col gap-1" role="status">
        <Text as="p" weight="medium">Private preview complete — no live capability enabled</Text>
        {Object.entries(result.outputs).map(([key, value]) =>
          <Text as="p" key={key} className="whitespace-pre-wrap [overflow-wrap:anywhere]">{value.text}</Text>)}
      </div>}
      {error && <Text as="p" tone="danger" role="alert">{error}</Text>}
    </>}
  </section>;
}
