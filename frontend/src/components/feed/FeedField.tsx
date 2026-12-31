import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Columns, Network, Rows } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import type { App, Entry } from '../../types';
import { hasSynergyField, pairKey } from '../workspace/fieldHome';
import { useSynergyField, type Suggestion, type Gap } from '../workspace/Synergy';
import { Explorer, returningToList, type Focus } from '../workspace/SynergyField';
import { useReadingRail } from './useReadingRail';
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
  const [selection, setSelection] = useState<{ key: string; focus: Focus } | { key: string; entry: string }>();
  const location=useLocation();
  const [list, setList] = useState(()=>returningToList(location.key));
  const [cluster,setCluster]=useState<string>();
  const [overview,setOverview]=useState(false);
  const previous = useRef<{ key: string; id: string; y: number } | undefined>(undefined);
  const hybrid = mode === 'hybrid';

  const items = useMemo(() => {
    if (!data?.proposal || !enabled) return [];
    const suggestions = [data.proposal, ...(data.others ?? [])];
    if (!filtered) return suggestions;
    const ids = new Set(entries.map(e => e.id));
    return suggestions.filter(s => ids.has(entryId(s.request) || '') || ids.has(entryId(s.offer) || ''));
  }, [data, enabled, entries, filtered]);
  const gaps=(data?.gaps??[]).filter(row=>!filtered || entries.some(e=>e.id===entryId(row.request)));
  const links=targets(items);
  for(const row of gaps){
    const id=entryId(row.request);
    if(id)links.set(id,{pair:row.request,part:'request'});
  }
  const chosen=hybrid && (items.find(i=>i.request===cluster)??gaps.find(i=>i.request===cluster));
  const shown=useMemo(()=>chosen ? entries.filter(e=>entryId(chosen.request)===e.id || ('offer' in chosen && typeof chosen.offer==='string' && entryId(chosen.offer)===e.id)) : entries,[chosen,entries]);
  function toggle(point:Gap|Suggestion){
    if(cluster===point.request){setCluster(undefined);return;}
    if(entries.some(e=>entryId(point.request)===e.id || ('offer' in point && entryId(point.offer)===e.id))){
      setCluster(point.request);window.scrollTo({top:0,behavior:'instant'});
    }
  }

  // Resolve a held reading position against each new projection. A connection
  // may arrive or be withdrawn while the user is still over the same post.
  const selected = selection?.key === key ? selection : undefined;
  const goalPath = data?.goal?.path;
  let focus: Focus | undefined;
  if (selected && 'entry' in selected) {
    const goal = goalPath && entryId(goalPath) === selected.entry;
    focus = links.get(selected.entry) ?? { pair: goal ? goalPath : '', part: 'match' };
  } else if (selected) {
    const { pair } = selected.focus;
    if (!pair || items.some(item => pairKey(item) === pair) || gaps.some(row => row.request === pair)) {
      focus = selected.focus;
    }
  }
  const rowFor = useCallback((id: string) => root?.querySelector<HTMLElement>(
    '[data-feed-row="' + CSS.escape(id) + '"]'
  ), [root]);
  const active = focus && items.find(item => pairKey(item) === focus.pair);
  const marked = active && focus && focus.part !== 'match' ? entryId(active[focus.part]) :
    focus?.part==='request' && gaps.some(g=>g.request===focus.pair) ? entryId(focus.pair) : null;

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

  const follow = useReadingRail(root, hybrid, shown, id => {
    setOverview(false);
    setSelection(old => old?.key === key && 'entry' in old && old.entry === id ? old : { key, entry: id });
  });

  const select = (next: Focus) => {
    setOverview(!next.pair);
    setSelection({ key, focus: next });
    if(chosen && !next.pair)setCluster(undefined);
    const item = items.find(s => pairKey(s) === next.pair);
    if (!hybrid || next.part === 'match') return;
    const path=item?.[next.part]??gaps.find(g=>g.request===next.pair)?.request;
    if(!path)return;
    if(chosen && (item?.request??path)!==chosen.request){
      setCluster(item?.request??path);
      window.scrollTo({top:0,behavior:'instant'});
      return;
    }
    const id = entryId(path);
    const row = id && rowFor(id);
    if (row) follow(row, true);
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
        {items.length || data?.goal
          ? <Explorer goal={data?.goal} gaps={gaps} filter={hybrid?toggle:undefined} filtered={Boolean(chosen)} compact={hybrid} id={workspace} items={items} list={list} setList={setList} focusFromFeed={overview?{pair:'',part:'match'}:focus} onSelect={select} />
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
      onFocusCapture: hybrid ? () => {
        const row = rowFor(id);
        if (row) follow(row, false);
      } : undefined,
    };
  };
  const reset=chosen && <button className="sf-reset" type="button" onClick={()=>setCluster(undefined)}>Show all entries</button>;
  return { mode, enabled, field, modes, rowProps, shown, reset };
}
