import { SynergyIcon } from '../../lib/synergyIdentity';
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { expandedPairs, fieldStop, rememberField } from '../workspace/fieldJourney';
import { useAssistantDockOptional } from '../../context/AssistantDockContext';
import { HelpCircle, ChevronRight, Columns, Rows } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import type { App, Entry } from '../../types';
import { hasSynergyField, pairKey } from '../workspace/fieldHome';
import { useSynergyField, type Suggestion, type Gap } from '../workspace/Synergy';
import { identity as pointId } from '../workspace/PurposeField';
import { Explorer, FieldLabel, FieldLoading, returningToList, type Focus } from '../workspace/SynergyField';
import { useReadingRail } from './useReadingRail';
import './FeedField.css';

type Mode = 'feed' | 'hybrid' | 'field';
const choices = [
  ['feed', 'Feed', Rows], ['hybrid', 'Hybrid', Columns], ['field', 'Field', SynergyIcon],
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

// The rail is sensitive to entry order. Preserve the array across a periodic
// review when the two cited records and the current Feed haven't changed.
function useLinkedEntries(entries:Entry[], first?:string|null, second?:string|null) {
  return useMemo(()=>first || second ? entries.filter(e=>e.id===first || e.id===second) : entries,
    [first,second,entries]);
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
  const { data, issue } = useSynergyField(app && viewer ? workspace : '', key);
  const enabled = Boolean(app && viewer && data?.enabled);
  // A pending projection can reserve space, never grant access or expose stale results.
  const loading = Boolean(app && viewer && !data && !issue);
  const measureLayout = enabled || loading;
  const [wide, setWide] = useState(false);
  const [preference, setPreference] = useState<{ key: string; mode: Mode }>();
  const desired = useMemo(() => preference?.key === key ? preference.mode : readMode(key), [key, preference]);
  const mode: Mode = !measureLayout || (desired === 'hybrid' && !wide) ? 'feed' : desired;
  const location=useLocation();
  const dock=useAssistantDockOptional();
  const [returning]=useState(()=>fieldStop(location.key,workspace));
  const [help,setHelp]=useState(false);
  const [selection, setSelection] = useState<{ key: string; focus: Focus } | { key: string; entry: string } | undefined>(()=>
    returning?.focus ? {key,focus:returning.focus} : returning?.entry ? {key,entry:returning.entry} : undefined);
  const [list, setList] = useState(()=>returning?.list??returningToList(location.key));
  const [cluster,setCluster]=useState<string|undefined>(returning?.cluster);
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
  const selected = selection?.key === key ? selection : undefined;
  // Shared evidence can be reached from several goals. Respect the exact
  // connection the reader selected while following either source into Feed.
  const preferred=selected && 'focus' in selected ? selected.focus.pair : cluster;
  const anchor=items.find(item=>pairKey(item)===preferred);
  const links=targets(anchor ? [anchor,...items] : items);
  for(const row of gaps){
    const id=entryId(row.request);
    if(id)links.set(id,{pair:row.request,part:'request'});
  }
  const linked=useCallback((point:Gap|Suggestion)=>{
    const first=entryId(point.request);
    const second='offer' in point && typeof point.offer==='string' && entryId(point.offer);
    return entries.filter(entry=>entry.id===first || entry.id===second);
  },[entries]);
  const sourceCount=(point:Gap|Suggestion)=>linked(point).length;
  const candidate=hybrid && (items.find(item=>pairKey(item)===cluster)??gaps.find(row=>row.request===cluster));
  const chosen=candidate && sourceCount(candidate)>0 ? candidate : undefined;
  const paths=chosen ? pointId(chosen) : undefined;
  const firstId=chosen && entryId(chosen.request);
  const secondId=chosen && 'offer' in chosen && typeof chosen.offer==='string' ? entryId(chosen.offer) : undefined;
  const shown=useLinkedEntries(entries,firstId,secondId);
  const unfiltered=useRef<number>();
  const resetting=useRef(false);
  function resetCluster(){
    resetting.current=true;
    setCluster(undefined);
  }
  function toggle(point:Gap|Suggestion){
    if(cluster===pointId(point)){resetCluster();return;}
    if(!sourceCount(point))return;
    unfiltered.current=window.scrollY;
    setCluster(pointId(point));
  }

  // Resolve a held reading position against each new projection. A connection
  // may arrive or be withdrawn while the user is still over the same post.
  const goalPath = data?.goal?.path;
  let focus: Focus | undefined;
  if (selected && 'entry' in selected) {
    const goal = goalPath && entryId(goalPath) === selected.entry;
    focus = links.get(selected.entry) ?? { pair: goal ? goalPath : '', part: 'match' };
  } else if (selected) {
    const { pair } = selected.focus;
    if (!pair || items.some(item => pairKey(item) === pair) || gaps.some(row => row.request === pair)) {
      focus = selected.focus;
    } else {focus={pair:'',part:'match'};}
  }
  const rowFor = useCallback((id: string) => root?.querySelector<HTMLElement>(
    '[data-feed-row="' + CSS.escape(id) + '"]'
  ), [root]);
  const active = focus && items.find(item => pairKey(item) === focus.pair);
  const reading=selected && 'entry' in selected ? selected.entry : undefined;
  const marked = active && focus && focus.part==='match' ? linked(active)[0]?.id :
    active && focus && focus.part !== 'match' ? entryId(active[focus.part]) :
    focus?.part==='request' && gaps.some(g=>g.request===focus.pair) ? entryId(focus.pair) : null;

  useLayoutEffect(() => {
    const container = root;
    if (!container || !measureLayout) return;
    const update = () => setWide(container.clientWidth >= 880);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(container);
    return () => observer.disconnect();
  }, [measureLayout, root]);

  // Keep the same visible feed row when changing column width. Hidden feed
  // stays mounted so filter choices and in-progress composer state survive.
  const change = (next: Mode) => {
    if (next==='hybrid' && !wide) dock?.closeDock();
    if (mode === next) return;
    if (next==='feed') setHelp(false);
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

  const pending=useRef(returning);
  const follow = useReadingRail(root, hybrid && enabled, shown, id => {
    if (pending.current || resetting.current || (selected && 'focus' in selected && id===marked && focus?.pair===selected.focus.pair)) return;
    setOverview(false);
    const panel=root?.querySelector<HTMLElement>('.sf-companion');
    if (panel && !panel.matches(':focus-within')) panel.scrollTop=0;
    setSelection(old => {
      if (old?.key===key && ('entry' in old ? old.entry===id : old.focus.pair===links.get(id)?.pair && old.focus.part===links.get(id)?.part)) return old;
      return { key, entry:id };
    });
  });

  useLayoutEffect(()=>{
    const back=pending.current;
    if (!back || !root || !enabled || mode==='feed' || (hybrid && !entries.length))return;
    const el=root.querySelector<HTMLElement>('.sf-companion');
    if(!el)return;
    const frame=requestAnimationFrame(()=>{
      pending.current=undefined;
      window.scrollTo({top:back.top,behavior:'instant'});
      el.scrollTop=back.aside;
      const row=(marked||back.entry) && rowFor((marked||back.entry)!);
      if(row && hybrid)follow(row,false);
      if(!back.source)root.querySelector<HTMLElement>('.sf-app-link')?.focus({preventScroll:true});
    });
    return ()=>cancelAnimationFrame(frame);
  },[root,enabled,mode,hybrid,marked,rowFor,follow,entries.length]);

  const priorCluster=useRef(paths);
  useLayoutEffect(()=>{
    if (priorCluster.current===paths)return;
    priorCluster.current=paths;
    const panel=root?.querySelector<HTMLElement>('.sf-companion');
    if (panel)panel.scrollTop=0;
    if (paths) {
      const row=shown[0] && rowFor(shown[0].id);
      window.scrollTo({top:0,behavior:'instant'});
      if(row)follow(row,false);
    } else if(resetting.current) {
      window.scrollTo({top:unfiltered.current??0,behavior:'instant'});
      unfiltered.current=undefined;
      resetting.current=false;
      const row=marked && rowFor(marked);
      if(row)follow(row,true);
    }
  },[paths,root,shown,marked,rowFor,follow]);

  const select = (next: Focus) => {
    setOverview(!next.pair);
    setSelection({ key, focus: next });
    if(chosen && !next.pair)setCluster(undefined);
    const item = items.find(s => pairKey(s) === next.pair);
    if (!hybrid) return;
    const path=next.part==='match' ? item && [item.request,item.offer].find(p=>entryId(p)===linked(item)[0]?.id) :
      item?.[next.part]??gaps.find(g=>g.request===next.pair)?.request;
    if(!path){if(chosen)setCluster(undefined);return;}
    if(chosen && next.pair!==pointId(chosen)){
      setCluster(next.pair);
      window.scrollTo({top:0,behavior:'instant'});
      return;
    }
    const id = entryId(path);
    const row = id && rowFor(id);
    if (row) follow(row, true);
  };

  const canMakeRoom=!!dock?.open && !wide && !!root && root.clientWidth+dock.width>=890 && window.innerWidth>=1080;
  const modes = enabled && (
    <div className="sf-modes" role="group" aria-label="Workspace feed layout">
      {choices.map(([value, label, Icon]) => (value !== 'hybrid' || wide || canMakeRoom) && (
        <button type="button" key={value} title={value==='hybrid' && canMakeRoom?'Close the assistant panel to make room for Hybrid':undefined} aria-pressed={mode === value} onClick={() => change(value)}>
          <Icon size={16} aria-hidden />{label}
        </button>
      ))}
    </div>
  );
  const identity = mode !== 'feed' && app && (
    <div className="sf-identity">
      <FieldLabel as={hybrid ? 'h2' : 'h1'} />
      <button className="sf-map-help" aria-expanded={help} onClick={()=>setHelp(!help)} aria-label="How to read the Field" title="How to read the Field"><HelpCircle size={16} aria-hidden/></button>
      <Link className="sf-app-link" aria-label="Open in Synergy" to={'/apps/' + app.id} state={{fieldFrom:location.key}} onClick={()=>{
        const pane=root?.querySelector<HTMLElement>('.sf-companion');
        const search=pane?.querySelector<HTMLInputElement>('.sf-ecosystem input')?.value;
        const lens=pane?.querySelector<HTMLElement>('.sf-ecosystem')?.dataset.lens;
        rememberField(location.key,{workspace,app:app.id,focus:focus?.pair ? focus : undefined,
          lens:lens===undefined?undefined:Number(lens),list,cluster,search,entry:reading,top:window.scrollY,
          expandedPairs:list ? expandedPairs(pane) : undefined,
          aside:pane?.scrollTop??0,inspecting:!!pane?.querySelector('.sf-selected .sf-detail')});
      }}>
        <span><span className="sf-home-word">Open in </span>Synergy</span><ChevronRight size={16} aria-hidden />
      </Link>
    </div>
  );
  const field = mode !== 'feed' && app && (
    <aside key={key} className="sf-companion no-native-scrollbar" aria-label="Synergy Field">
      <div className="sf-shell">
        {hybrid && identity}
        {help && <p className="sf-orient">{hybrid && 'Move over an entry or scroll to follow it. '}
          {data?.goal?.outcomes ? 'Pick a number to focus on a goal. Select a bullseye for a possible connection or a document to check the evidence.' :
            'Select a point to see how it relates to the goal. Open its source to check the evidence.'}</p>}
        {loading ? <FieldLoading /> : items.length || data?.goal
          ? <Explorer unlinked={hybrid && !overview && !focus?.pair && !!items.length} appId={app.id} goal={data?.goal} gaps={gaps} sourceCount={hybrid?sourceCount:undefined} filter={hybrid?toggle:undefined} filtered={Boolean(chosen)} compact={hybrid} id={workspace} items={items} list={list} setList={setList} focusFromFeed={overview?{pair:'',part:'match'}:focus} onSelect={select} />
          : <p className="sf-empty" role="status">{filtered ? 'No suggested connections for these entries.' : 'No suggested connections to show.'}</p>}
      </div>
    </aside>
  );
  const rowProps = (id: string) => {
    if (!enabled) return {};
    const target = hybrid && links.get(id);
    return {
      'data-feed-row': id,
      'data-field-muted': hybrid && selected && 'focus' in selected && id!==marked ? true : undefined,
      'data-suggested': target ? (marked === id ? 'selected' : 'related') : undefined,
      onFocusCapture: hybrid ? () => {
        const row = rowFor(id);
        if (row) follow(row, false);
      } : undefined,
    };
  };
  const reset=chosen && <button className="sf-reset" type="button" onClick={resetCluster}>Show all entries</button>;
  const hasLayout = enabled || (loading && mode !== 'feed');
  const entryProjection = { workspace, viewer, app:app?.id, data, selected:focus?.pair };
  return { entryProjection, mode, hasLayout, field, heading: mode === 'field' && identity, modes, rowProps, shown, reset };
}
