import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Columns, Network, Rows } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { App, Entry } from '../../types';
import { hasSynergyField, pairKey } from '../workspace/fieldHome';
import { useSynergyField, type Suggestion } from '../workspace/Synergy';
import { Explorer, type Focus } from '../workspace/SynergyField';
import './FeedField.css';

type Mode = 'feed' | 'hybrid' | 'field';
const choices = [
  ['feed', 'Feed', Rows], ['hybrid', 'Hybrid', Columns], ['field', 'Field', Network],
] as const;

function readMode(key: string): Mode {
  try {
    const value = localStorage.getItem(key);
    if (value === 'field' || value === 'feed') return value;
  } catch { /* Private browsing can disable preferences. */ }
  return 'hybrid';
}

function entryId(path: string) {
  return new URLSearchParams(path.split('?')[1] || '').get('entry');
}

function targets(items: Suggestion[]) {
  const index = new Map<string, Focus>();
  for (const item of items) {
    for (const part of ['request', 'offer'] as const) {
      const id = entryId(item[part]);
      if (id && !index.has(id)) index.set(id, { pair: pairKey(item), part });
    }
  }
  return index;
}

// Join two already-authorized views by exact entry ID. No second feed request,
// text-based identity guesses, or extra page reads to locate an older source.
export function useFeedField(root: HTMLDivElement | null, apps: App[], workspace: string, viewer: string | undefined, entries: Entry[], filtered: boolean) {
  const app = apps.find(a => a.workspace_id === workspace && hasSynergyField(a));
  const key = 'integral:feed-layout:' + viewer + ':' + workspace;
  const { data } = useSynergyField(app && viewer ? workspace : '', key);
  const enabled = Boolean(app && viewer && data?.enabled);
  const [wide, setWide] = useState(false);
  const [preference, setPreference] = useState<{ key: string; mode: Mode }>();
  const desired = useMemo(() => preference?.key === key ? preference.mode : readMode(key), [key, preference]);
  const mode: Mode = !enabled || (desired === 'hybrid' && !wide) ? 'feed' : desired;
  const [selection, setSelection] = useState<{ key: string; focus: Focus }>();
  const [list, setList] = useState(false);
  const previous = useRef<{ key: string; id: string; y: number } | undefined>(undefined);
  const hybrid = mode === 'hybrid';

  const items = useMemo(() => {
    if (!data?.proposal || !enabled) return [];
    const suggestions = [data.proposal, ...(data.others ?? [])];
    if (!filtered) return suggestions;
    const ids = new Set(entries.map(e => e.id));
    return suggestions.filter(s => ids.has(entryId(s.request) || '') || ids.has(entryId(s.offer) || ''));
  }, [data, enabled, entries, filtered]);
  const links = useMemo(() => targets(items), [items]);
  const focus = selection?.key === key && items.some(item => pairKey(item) === selection.focus.pair)
    ? selection.focus : undefined;
  const rowFor = useCallback((id: string) => root?.querySelector<HTMLElement>(
    '[data-feed-row="' + CSS.escape(id) + '"]'
  ), [root]);
  const linkedIds = useMemo(() => entries.filter(e => links.has(e.id)).map(e => e.id), [entries, links]);
  const active = focus && items.find(item => pairKey(item) === focus.pair);
  const marked = active && focus && focus.part !== 'match' ? entryId(active[focus.part]) : null;

  useLayoutEffect(() => {
    const container = root;
    if (!container || !enabled) return;
    const update = () => setWide(container.clientWidth >= 880);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(container);
    return () => observer.disconnect();
  }, [enabled, root]);

  // Keep the same visible feed row when changing column width. Hidden feed
  // stays mounted so filter choices and in-progress composer state survive.
  const change = (next: Mode) => {
    if (mode === next) return;
    if (mode !== 'field') {
      const row = Array.from(root?.querySelectorAll<HTMLElement>('[data-feed-row]') ?? [])
        .find(el => el.getBoundingClientRect().bottom > 200);
      previous.current = row ? { key, id: row.dataset.feedRow!, y: row.getBoundingClientRect().top } : undefined;
    }
    setPreference({ key, mode: next });
    try { localStorage.setItem(key, next); } catch { /* Keep it for this page. */ }
  };
  useLayoutEffect(() => {
    if (mode === 'field') return;
    const saved = previous.current;
    if (!saved || saved.key !== key) return;
    previous.current = undefined;
    const row = rowFor(saved.id);
    if (row) window.scrollBy(0, row.getBoundingClientRect().top - saved.y);
  }, [mode, rowFor, key]);

  const scrollTarget = useRef<string | null>(null);
  const finishTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => {
    window.clearTimeout(finishTimer.current);
    scrollTarget.current = null;
  }, [key, mode]);
  useEffect(() => {
    if (!hybrid || !linkedIds.length) return;
    const sync = () => {
      if (scrollTarget.current) return;
      const middle = (innerHeight + 150) / 2;
      const closest = linkedIds.map(id => ({ id, rect: rowFor(id)?.getBoundingClientRect() }))
        .filter(({ rect }) => rect && rect.bottom > 160 && rect.top < innerHeight)
        .sort((a,b) => Math.abs((a.rect!.top + a.rect!.bottom)/2 - middle)
          - Math.abs((b.rect!.top + b.rect!.bottom)/2 - middle))[0];
      const next = closest && links.get(closest.id);
      if (next) setSelection(old => old?.key === key && old.focus.pair === next.pair && old.focus.part === next.part
        ? old : { key, focus: next });
    };
    let frame = 0;
    const onScroll = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(sync);
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => { window.removeEventListener('scroll', onScroll); cancelAnimationFrame(frame); };
  }, [hybrid, linkedIds, links, key, rowFor]);

  const select = (next: Focus) => {
    setSelection({ key, focus: next });
    const item = items.find(s => pairKey(s) === next.pair);
    if (!hybrid || !item || next.part === 'match') return;
    const id = entryId(item[next.part]);
    const row = id && rowFor(id);
    if (!row) return;
    const rect = row.getBoundingClientRect();
    if (rect.top >= 170 && rect.bottom <= innerHeight) return;
    scrollTarget.current = id;
    row.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
    window.clearTimeout(finishTimer.current);
    finishTimer.current = window.setTimeout(() => { scrollTarget.current = null; }, 750);
  };

  const modes = enabled && (
    <div className="sf-modes" role="group" aria-label="Workspace feed layout">
      {choices.map(([value, label, Icon]) => (value !== 'hybrid' || wide) && (
        <button type="button" key={value} aria-pressed={mode === value} onClick={() => change(value)}>
          <Icon size={16} aria-hidden />{label}
        </button>
      ))}
    </div>
  );
  const field = enabled && mode !== 'feed' && app && (
    <aside key={key} className="sf-companion" aria-label="Synergy Field">
      <div className="sf-shell">
        {hybrid && <h2>Field</h2>}
        <Link className="sf-app-link" to={'/apps/' + app.id}>Synergy Home</Link>
        {items.length
          ? <Explorer compact={hybrid} id={workspace} items={items} list={list} setList={setList} focusFromFeed={focus} onSelect={select} />
          : <p className="sf-empty" role="status">{filtered ? 'No suggested connections for these entries.' : 'No suggested connections to show.'}</p>}
      </div>
    </aside>
  );
  const rowProps = (id: string) => {
    if (!enabled) return {};
    const target = hybrid && links.get(id);
    return {
      'data-feed-row': id,
      'data-suggested': target ? (marked === id ? 'selected' : 'related') : undefined,
      onFocusCapture: target ? () => setSelection({ key, focus: target }) : undefined,
    };
  };
  return { mode, enabled, field, modes, rowProps };
}
