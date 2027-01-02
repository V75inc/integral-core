import { SynergyIcon } from '../../lib/synergyIdentity';
import { useEffect, useRef, useState } from 'react';
import { expandedPairs, fieldStop, rememberField } from './fieldJourney';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ArrowUpRight, Boxes, Check, ChevronRight, Users, List, MapPin, MessageCircle, Network, ScanBarcode, Search } from 'lucide-react';
import { identity, orderedNeeds, PurposeField } from './PurposeField';
import { Button, Skeleton } from '../ui';
import { AddEvidence } from './SynergyEvidence';
import { ReviewActions, SynergySettings, useSynergySettingsAvailable, useSynergyField, type Suggestion, type Goal, type Gap } from './Synergy';
import { pairKey } from './fieldHome';
import './SynergyField.css';

type Part = 'request' | 'offer' | 'match';
export type Focus = { pair: string; part: Part; preview?:boolean; lens?:number };


function describe(item: Suggestion) {
  const suffix = item.labels?.notation === 'suffix' ? ' ' + item.labels.unit : '';
  const plural = item.labels?.notation === 'plural';
  const resource = item.resource + (plural && item.requested !== 1 ? 's' : '');
  const need = suffix ? item.resource + ' · ' + item.requested + suffix : item.requested + ' ' + resource;
  const supply = item.available + suffix + ' available';
  const offered = item.labels?.right ?? 'Offer';
  return { need, supply, offered, request: (item.labels?.left ?? 'Request') + ' · ' + need, offer: offered + ' · ' + supply };
}

// Restore scroll and keyboard focus only after the current, authorized
// projection resolves the reference. Browser history contains no source data.
type ReturnPosition = { scroll:number; dock:number; key: string; list: boolean; index: number; part: Part; target: string };
let lastExit: ReturnPosition | undefined;

function savePosition(position: ReturnPosition) {
  lastExit = position;
}

function consumePosition(position: ReturnPosition) {
  if (position !== lastExit) return false;
  lastExit = undefined;
  return true;
}

export function returningToList(key:string) {return lastExit?.key===key && lastExit.list}
function Connection({ item, id, part, onExit }: {
  item: Suggestion; id: string; part: Part | 'list'; onExit: (target: string) => void;
}) {
  const labels = describe(item);
  const heading = part === 'list' ? labels.need : part === 'match' ? 'Why these match' : labels[part];
  const Icon = part === 'request' ? Search : part === 'offer' ? (item.labels?.notation === 'plural' ? Boxes : Users) : SynergyIcon;
  // The two amounts are already visible on the graph and the source links.
  const explanation = item.labels?.question ?? item.why;
  return (
    <article className="sf-detail">
      <div className="sf-summary">
        <div className="sf-copy">
          <h2 aria-live="polite"><Icon aria-hidden size={17} />{heading}</h2>
          <p>{explanation}</p>
        </div>
        {item.conversation && (
          <Link data-exit="chat" className="sf-chat" to={`/agent?thread=${encodeURIComponent(item.conversation)}`}
            onClick={() => onExit('chat')}>
            <MessageCircle size={17} aria-hidden />Open in Chat
          </Link>
        )}
      </div>
      <div className="sf-sources">
        {(['request', 'offer'] as const).map(kind => (
          <Link key={kind} data-exit={kind} to={item[kind]} onClick={() => onExit(kind)}
            className={part === kind ? 'sf-chosen' : ''}>
            {part === kind && <Check size={15} aria-hidden />}
            <span>{labels[kind]}</span><ArrowUpRight size={15} aria-hidden />
          </Link>
        ))}
      </div>
      {item.aliasReview && <details className="sf-basis"><summary>Why this suggestion?</summary>{item.why}</details>}
      <ReviewActions key={item.reference ?? item.action} id={id} item={item} />
    </article>
  );
}

function MapView({ items, active, part, select, compact }: {
  compact: boolean;
  items: Suggestion[]; active: number; part: Part; select: (index: number, part: Part) => void;
}) {
  // A shared loan is one source, even when it fits several different requests.
  const offers = [...new Set(items.map(item => item.offer))];
  const single = items.length === 1;
  const height = single ? (compact ? 248 : 300) : items.length * 178 + 50;
  const row = (index: number, count: number) => (index + .5) * (height - 40) / count;
  const left = (i: number) => single ? (compact ? 87 : 113) : row(i, items.length);
  const right = (i: number) => single ? (compact ? 123 : 159) : row(i, offers.length);
  const mid = (i: number) => single ? (compact ? 77 : 96) : left(i);
  const current = items[active];

  function node(item: Suggestion, index: number, kind: 'request' | 'offer', y: number) {
    const need = kind === 'request';
    const labels = describe(item);
    const Glyph = need ? (item.marker === 'scan' ? ScanBarcode : Search)
      : item.labels?.notation === 'plural' ? Boxes : Users;
    const linked = current?.[kind] === item[kind];
    return (
      <button type="button" key={item[kind]} className={`sf-node sf-${kind}`} data-linked={linked}
        style={{ top: y }} aria-pressed={linked && part === kind} aria-label={labels[kind]}
        onClick={() => select(index, !compact && linked && part === kind ? 'match' : kind)}>
        <span className="sf-orb"><Glyph size={25} strokeWidth={1.7} aria-hidden /></span>
        <span className="sf-node-label"><span>{need ? (item.labels?.left ?? 'Request') : labels.offered}</span>
          <strong>{need ? labels.need : labels.supply}</strong>
        </span>
      </button>
    );
  }

  return (
    <div className="sf-map" style={{ height }} role="group" aria-label="Suggested connections">
      <svg className="sf-edges" viewBox={`0 0 1000 ${height}`} preserveAspectRatio="none" aria-hidden>
        {items.map((item, i) => {
          const end = right(offers.indexOf(item.offer));
          const path = `M 200 ${left(i)} C 320 ${left(i)} 355 ${mid(i)} 500 ${mid(i)} S 675 ${end} 800 ${end}`;
          return <path key={pairKey(item)} d={path} data-active={i === active} vectorEffect="non-scaling-stroke" />;
        })}
      </svg>
      {items.map((item, i) => node(item, i, 'request', left(i)))}
      {items.map((item, i) => (
        <button type="button" key={pairKey(item)} className="sf-match" style={{ top: mid(i) }}
          aria-label={`Suggested connection ${i+1}: ${describe(item).need} · ${describe(item).supply}`}
          data-linked={i === active} aria-pressed={i === active && part === 'match'} onClick={() => select(i, 'match')}>
          <span className="sf-junction"><SynergyIcon size={17} aria-hidden /></span>
          <span>Suggested</span>
        </button>
      ))}
      {offers.map((url, i) => {
        const index = current?.offer === url ? active : items.findIndex(item => item.offer === url);
        return node(items[index], index, 'offer', right(i));
      })}
    </div>
  );
}

export function Explorer({ id, items, list, setList, focusFromFeed, onSelect, compact = false, goal, gaps=[],filter,filtered, sourceCount, unlinked, appId }: {
  goal?:Goal; gaps?:Gap[]; filter?:(point:Gap|Suggestion)=>void; filtered?:boolean;
  compact?: boolean; sourceCount?:(p:Gap|Suggestion)=>number; unlinked?:boolean; appId?:string;
  focusFromFeed?: Focus; onSelect?: (focus: Focus) => void;
  id: string; items: Suggestion[]; list: boolean; setList: (state: boolean) => void;
}) {
  const { key, state } = useLocation();
  const [restore] = useState(() => lastExit?.key === key ? lastExit : undefined);

  const [visit]=useState(()=>fieldStop(key,id,appId) ?? (appId ? fieldStop(state?.fieldFrom,id,appId) : undefined));
  const restored = goal && visit?.focus && !visit.list
    ? orderedNeeds(items,gaps,goal.discovery).find(p=>identity(p)===visit.focus?.pair) : undefined;
  const initialLens = restored && items.some(row=>pairKey(row)===identity(restored) && row.goalIndex===visit?.lens) ? visit?.lens :
    appId && !compact && Number.isInteger(state?.fieldGoal) && goal?.outcomes?.[state.fieldGoal] ? state.fieldGoal : undefined;
  // Reading the Feed only lights the matching path. Open details on a deliberate
  // selection or when returning to an inspected source.
  const [localFocus, setFocus] = useState<Focus | undefined>(() => {
    if (visit?.reader && visit.focus && !restored) return { ...visit.focus, preview:true };
    if (restored) return { pair:identity(restored), part:visit?.focus?.part ?? 'match', preview:!visit?.inspecting };
    if (!goal && items.length) return { pair:pairKey(items[restore?.index ?? 0] ?? items[0]), part:restore?.part ?? 'match' };
    return undefined;
  });
  // A later pass over a previously inspected row should only light the graph.
  if (goal && focusFromFeed && localFocus?.pair && focusFromFeed.pair!==localFocus.pair) {
    setFocus(undefined);
  }
  const focus: Focus = focusFromFeed ?? localFocus ?? {pair:'',part:'match'};
  const root = useRef<HTMLDivElement>(null);
  const index = items.findIndex(item => pairKey(item) === focus.pair);
  const active = Math.max(index, 0);
  const quiet=compact && focusFromFeed?.pair==='';
  const part = index < 0 ? 'match' : focus.part;
  function remember(i:number,target:string,lens?:number,search?:string,reference?:string) {
    const point=orderedNeeds(items,gaps,goal?.discovery)[i];
    const source=reference ?? (point && (target==='request' ? point.request : target==='offer' && 'offer' in point ? point.offer : undefined));
    rememberField(key,{workspace:id,app:appId??'',list,top:window.scrollY,aside:root.current?.closest('.sf-companion')?.scrollTop??0,
      focus:point ? {pair:identity(point),part:focus.part} : undefined,source,lens,inspecting:!reference,search,
      expandedPairs:list ? expandedPairs(root.current) : undefined,
      cluster:filtered && point ? identity(point) : undefined});
    savePosition({key,scroll:window.scrollY,dock:root.current?.closest('.sf-companion')?.scrollTop??0,
      index:i,part:focus.part,target,list});
  }
  useEffect(() => {
    if (!restore || lastExit!==restore) return;
    const frame=requestAnimationFrame(()=>{
      const node=root.current;
      if (!node || !consumePosition(restore)) return;
      const row=restore.target==='goal' || restore.target.startsWith('review-') ?node:Array.from(node.querySelectorAll('.sf-detail')).find(el=>
        (!visit?.focus || !el.hasAttribute('data-pair') || el.getAttribute('data-pair')===visit.focus.pair) &&
        (!visit?.source || el.querySelector('[data-exit="'+restore.target+'"]')?.getAttribute('href')===visit.source));
      const destination=row?.querySelector<HTMLElement>(`[data-exit="${restore.target}"]`);
      const link=visit?.source && destination?.getAttribute('href')!==visit.source ? undefined : destination;
      const aside=node.closest('.sf-companion');
      if(aside)aside.scrollTop=restore.dock;
      window.scrollTo({top:restore.scroll,behavior:'instant'});
      link?.focus({preventScroll:true});
    });
    return ()=>cancelAnimationFrame(frame);
  },[restore,list,visit]);
  if(goal) return <div ref={root}><PurposeField id={id} compact={compact} goal={goal} gaps={gaps} items={items}
    reviewOpen={!!restore?.target.startsWith('review-')} list={list} setList={setList} focus={focus.pair ? focus : undefined} initialLens={initialLens} initialSearch={visit?.search} openInsights={visit?.expandedPairs}
    unlinked={unlinked || Boolean(!compact && !localFocus && !focusFromFeed && visit?.entry && !visit.focus) || Boolean(focus.pair && focus.pair!==goal.path && !orderedNeeds(items,gaps,goal.discovery).some(p=>identity(p)===focus.pair))}
    inspecting={Boolean(!localFocus?.preview && localFocus?.pair && localFocus.pair === focus.pair)}
    select={next=>{setFocus(next);onSelect?.(next)}} onExit={remember} sourceCount={sourceCount} filter={filter} filtered={filtered}/></div>;
  const select = (i: number, next: Part) => {
    const target = { pair: pairKey(items[i]), part: next };
    setFocus(target);
    onSelect?.(target);
  };
  return (
    <div ref={root} onKeyDown={event => {
      if (event.key === 'Escape' && !list && part !== 'match') {
        select(active, 'match');
        root.current?.querySelectorAll<HTMLButtonElement>('.sf-match')[active]?.focus();
      }
    }}>
      <div className="sf-tools">
        <span role="status">{items.length} suggested connection{items.length === 1 ? '' : 's'}</span>
        <div className="sf-switch" role="group" aria-label="Field view">
          <button type="button" aria-pressed={!list} onClick={() => setList(false)}><Network aria-hidden size={16} />Map</button>
          <button type="button" aria-pressed={list} onClick={() => setList(true)}><List aria-hidden size={17} />List</button>
        </div>
      </div>
      {!list && <MapView compact={compact} items={items} active={quiet?-1:active} part={part} select={select} />}
      <div className={list ? 'sf-list' : 'sf-selected'}>
        {quiet && !list && <p className="sf-basis">Select a connection to explore its sources.</p>}
        {(list ? items : quiet?[]:[items[active]]).map((item, i) => (
          <div key={pairKey(item)}>
            {list && <button type="button" className="sf-locate" onClick={() => {
              select(i, 'match');
              setList(false);
              requestAnimationFrame(() => root.current?.querySelectorAll<HTMLButtonElement>('.sf-match')[i]?.focus());
            }}><MapPin size={15} aria-hidden /> Show on map</button>}
            <Connection id={id} item={item} part={list ? 'list' : part}
              onExit={target => remember(list ? i : active,target)} />
          </div>
        ))}
      </div>
    </div>
  );
}

/** The Field is the location. The purpose is the headline within it. */
export function FieldLabel({ as: Heading = 'h1' }: { as?: 'h1' | 'h2' }) {
  return <Heading className="sf-field-label" aria-label="Field"><SynergyIcon size={17} aria-hidden />Field</Heading>;
}

/** Reserve the purpose and map area without inventing evidence or connections. */
export function FieldLoading() {
  return (
    <div className="sf-loading">
      <div aria-hidden="true" className="sf-loading-shapes">
        <Skeleton className="h-6 w-4/5" />
        <Skeleton className="h-5 w-2/5" />
        <div className="sf-loading-map">
          <Skeleton className="sf-loading-point" />
          <Skeleton className="sf-loading-point" />
          <Skeleton className="sf-loading-point" />
        </div>
      </div>
      <p role="status" className="sf-copy text-center">Loading Field…</p>
    </div>
  );
}

export function SynergyField({ id, appId }: { id: string; appId: string }) {
  const { key,state } = useLocation();
  const navigate=useNavigate();
  const origin=fieldStop(state?.fieldFrom,id,appId);
  const [list, setList] = useState(() => lastExit?.key===key ? lastExit.list : !!origin?.list);
  const { data, issue, reload } = useSynergyField(id);
  const canConfigure = useSynergySettingsAvailable(id,true);
  const [settings,setSettings] = useState(false);
  const items = data?.proposal ? [data.proposal, ...(data.others ?? [])] : [];
  return (
    <div className="sf-shell">
      <div className="sf-title">
        <div className="sf-identity">
          <FieldLabel />
          {origin && <Button type="button" variant="ghost" size="sm" onClick={()=>navigate(-1)}>{origin.reader ? 'Back to entry' : 'Back to Feed'}</Button>}
          <Link to={`/apps/${appId}?section=tracks`}>App details <ChevronRight size={16} aria-hidden /></Link>
        </div>
        {canConfigure && <div className="sf-manage">
          {data?.goal?.goalTrack && <Link className="text-sm font-medium text-[var(--link)] hover:underline" to={'/tracks/'+data.goal.goalTrack}>Outcomes</Link>}
          <AddEvidence key={id} track={data?.enabled ? data.goal?.evidenceTrack : undefined} refresh={reload}/>
          <Button type="button" variant="ghost" size="sm" onClick={()=>setSettings(true)}>Settings</Button>
        </div>}
      </div>
      {settings && canConfigure && <SynergySettings key={id} id={id} example={data?.goal?.controlled ? data.goal : undefined} close={()=>setSettings(false)} />}
      {issue ? <div className="sf-empty" role="status">{issue}
        {!issue.includes('Retrying') && <button type="button" onClick={reload}>Try again</button>}
      </div> : !data ? <FieldLoading /> : !data.enabled ? (
        <p className="sf-empty" role="status">{canConfigure ? 'Start with an outcome or explore approved sources broadly. Set your purpose and access above.' : 'The Field is inactive in this workspace.'}</p>
      ) : (
        <section aria-label="Synergy Field">
          {items.length || data.goal ? <Explorer appId={appId} goal={data.goal} gaps={data.gaps} id={id} items={items} list={list} setList={setList} /> : <p className="sf-empty" role="status">No suggested connections to show.</p>}
        </section>
      )}
    </div>
  );
}
