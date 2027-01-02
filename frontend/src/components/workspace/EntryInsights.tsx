import { SynergyIcon } from '../../lib/synergyIdentity';
import { useContext, useId, useLayoutEffect, useRef, useState, type MouseEvent } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { ArrowUpRight, ChevronLeft, ChevronRight } from 'lucide-react';
import { appsApi } from '../../api';
import { appsListQueryKey } from '../../queryKeys';
import { IconButton, Text } from '../../ui';
import { EntryProjectionContext, type EntryProjection } from './entryProjection';
import { fieldGraph } from './fieldGraph';
import { hasSynergyField, pairKey } from './fieldHome';
import { entryStop, entryStopKey, fieldStop, rememberField } from './fieldJourney';
import { EntryBrief } from './InsightBrief';
import { insightBrief } from './insightVoice';
import { InsightOutcome, InsightSources, InsightTools } from './InsightEvidence';
import { useSynergyField } from './Synergy';
import './PurposeField.css';
import './EntryInsights.css';

type Source = { workspace: string; viewer: string; entry: string; track: string };

// The Field projection is already scoped to the current viewer, Outcome,
// receipt and both sources. Never count candidate inputs, text matches or
// a cached copy of a previously visible insight.
function citations(data: EntryProjection['data'], path: string) {
  if (!data?.enabled || !data.proposal || !data.goal) return [];
  const goal = data.goal;
  const labels = goal.outcomes?.length ? goal.outcomes : [goal.title];
  const items = [data.proposal, ...(data.others ?? [])].filter(item =>
    item.request !== item.offer && item.why?.trim() &&
    [item.request, item.offer].every(url => /^\/tracks\/[\w.-]+\?entry=[\w.-]+$/.test(url)) &&
    (!goal.outcomeIds || (item.goalIndex !== undefined && !!item.outcomeId &&
      goal.outcomeIds[item.goalIndex] === item.outcomeId)));
  const source = fieldGraph(labels, items).records.find(r => r.path === path);
  return source?.citations.sort((a,b) => Number(!!a.item.historical) - Number(!!b.item.historical)) ?? [];
}

export default function EntryInsights(props: Source) {
  const feed = useContext(EntryProjectionContext);
  if (!feed) return <Standalone {...props} />;
  if (feed.workspace !== props.workspace || feed.viewer !== props.viewer || !feed.app) return null;
  return <Related {...props} projection={feed} inFeed />;
}

function Standalone(props: Source) {
  const { workspace, viewer } = props;
  const apps = useQuery({
    queryKey: appsListQueryKey('sidebar', workspace),
    queryFn: () => appsApi.list(),
    staleTime: 30000,
    retry: false,
  });
  const app = apps.data?.find(a => a.workspace_id === workspace && hasSynergyField(a));
  const {data} = useSynergyField(app?.id && !apps.isError ? workspace : '', JSON.stringify([viewer, app?.id]), true);
  if (!app || apps.isError) return null;
  return <Related {...props} projection={{ workspace, viewer, app:app.id, data }} />;
}

function Related({workspace, viewer, entry, track, projection, inFeed = false}:
  Source & {projection: EntryProjection; inFeed?: boolean}) {
  const { app, data } = projection;
  const { key, state } = useLocation();
  const path = '/tracks/' + encodeURIComponent(track) + '?entry=' + encodeURIComponent(entry);
  const rows = citations(data, path);
  const [visit] = useState(() => {
    const prior = entryStop(key, workspace, viewer);
    return prior?.entry === entry ? prior : fieldStop(state?.fieldReturn, workspace);
  });
  const [selection, select] = useState<string>();
  const [expanded, expand] = useState<string | undefined>(() => visit?.reader?.expanded ? visit.focus?.pair : undefined);
  const expected = selection ?? visit?.focus?.pair ?? projection.selected;
  const index = Math.max(0, rows.findIndex(row => pairKey(row.item) === expected));
  const current = rows[index];
  const pair = current && pairKey(current.item);
  // Keep the reading position when the Feed behind a dialog scrolls or a
  // refresh reorders the results. Retain only the key, never stale evidence.
  if (current && pair !== selection) select(pair);
  const root = useRef<HTMLElement>(null);
  const details = useId();
  const restored = useRef(false);
  const reveal = useRef<HTMLButtonElement | null>(null);

  // Move only the entry scroller, only on an explicit expansion. If the
  // evidence is taller than the viewport, keep the disclosure within reach.
  useLayoutEffect(() => {
    const trigger = reveal.current;
    reveal.current = null;
    if (!trigger?.isConnected || !expanded || expanded !== pair || !root.current) return;
    const panel = trigger.closest<HTMLElement>('.overflow-y-auto');
    if (!panel) return;
    const frame = panel.getBoundingClientRect();
    const hidden = root.current.getBoundingClientRect().bottom - frame.bottom + 8;
    const available = trigger.getBoundingClientRect().top - frame.top - 8;
    const delta = Math.min(hidden, available);
    if (delta > 0) panel.scrollBy({
      top: delta,
      behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
    });
  }, [expanded, pair]);

  // Reopen a reference only after a fresh, matching read. Never use history
  // to reconstruct missing content or shift focus to a different connection.
  useLayoutEffect(() => {
    if (restored.current || !visit?.reader || visit.app !== app || pair !== visit.focus?.pair || !root.current) return;
    const { reader } = visit;
    const frame = requestAnimationFrame(() => {
      const dest = root.current?.querySelector<HTMLAnchorElement>('[data-anchor="' + reader.anchor + '"]');
      if (!dest) return;
      restored.current = true;
      window.scrollTo({ top: visit.top, behavior: 'instant' });
      const panel = dest.closest<HTMLElement>('.overflow-y-auto');
      if (panel) panel.scrollTop = reader.scroll;
      dest.focus({preventScroll:true});
      dest.scrollIntoView?.({ block:'nearest', behavior:'instant' });
    });
    return () => cancelAnimationFrame(frame);
  }, [app, pair, visit]);

  if (!current || !app || !data?.goal) return null;
  const { item, part } = current;
  const outcome = data.goal.outcomes?.[item.goalIndex ?? 0] ?? data.goal.title;
  const isOpen = expanded === pair;
  const { summary, question } = insightBrief(item);
  const step = (by: number) => {
    select(pairKey(rows[(index + by + rows.length) % rows.length].item));
    expand(undefined);
  };
  const save = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.button || event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return;
    const node = event.currentTarget;
    rememberField(entryStopKey(key), {
      workspace, app, entry, focus: { pair, part:'match' }, inspecting:false, list:false,
      top:window.scrollY, aside:0,
      reader:{viewer, modal:inFeed, expanded:isOpen, anchor:node.dataset.anchor!,
        scroll:node.closest<HTMLElement>('.overflow-y-auto')?.scrollTop ?? 0},
    });
  };

  return <section className="entry-insights" aria-label="Synergy insights" ref={root}>
    <div className="entry-insights-heading">
      <Text as="h3" variant="heading-sm" tone="muted" weight="semibold" className="inline-flex items-center gap-2">
        <SynergyIcon className="entry-insights-mark" size={18} aria-hidden />Synergy
      </Text>
      {rows.length > 1 && <div className="entry-insights-pager" role="group" aria-label="Browse insights">
        <IconButton size="md" shape="circle" className="min-h-11 min-w-11"
          label="Previous insight" onClick={() => step(-1)}>
          <ChevronLeft size={17} aria-hidden />
        </IconButton>
        <Text variant="body-sm" tone="muted" numeric>{index + 1} of {rows.length}</Text>
        <IconButton size="md" shape="circle" className="min-h-11 min-w-11"
          label="Next insight" onClick={() => step(1)}>
          <ChevronRight size={17} aria-hidden />
        </IconButton>
      </div>}
    </div>
    <EntryBrief text={summary} pair={pair} />
    <InsightTools controls={details} open={isOpen} onToggle={event => {
      reveal.current = isOpen ? null : event.currentTarget;
      expand(isOpen ? undefined : pair);
    }}>
      <Link data-anchor="field" to={'/apps/' + app} state={{fieldFrom:entryStopKey(key)}} onClick={save}>
        <Text variant="subtitle" tone="inherit" weight="medium">Explore in Field</Text>
        <ArrowUpRight size={15} aria-hidden />
      </Link>
    </InsightTools>
    <div id={details} hidden={!isOpen}>
      {isOpen && <div className="entry-insights-detail">
        <InsightOutcome title={outcome} />
        <InsightSources item={item} current={part} navigation={() => ({'data-anchor':'source', onClick:save})} />
        {question && <Text as="p" variant="body" tone="muted">{question}</Text>}
      </div>}
    </div>
  </section>;
}
