import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ArrowUpRight, Boxes, Check, ChevronRight, Users, List, MapPin, MessageCircle, Network, ScanBarcode, Search, Sparkles } from 'lucide-react';
import { identity, orderedNeeds, PurposeField } from './PurposeField';
import { Button } from '../ui';
import { ReviewActions, SynergySettings, useSynergySettingsAvailable, useSynergyField, type Suggestion, type Goal, type Gap } from './Synergy';
import { pairKey } from './fieldHome';
import './SynergyField.css';

type Part = 'request' | 'offer' | 'match';
export type Focus = { pair: string; part: Part };


function describe(item: Suggestion) {
  const suffix = item.labels?.notation === 'suffix' ? ' ' + item.labels.unit : '';
  const plural = item.labels?.notation === 'plural';
  const resource = item.resource + (plural && item.requested !== 1 ? 's' : '');
  const need = suffix ? item.resource + ' · ' + item.requested + suffix : item.requested + ' ' + resource;
  const supply = item.available + suffix + ' available';
  const offered = item.labels?.right ?? 'Offer';
  return { need, supply, offered, request: (item.labels?.left ?? 'Request') + ' · ' + need, offer: offered + ' · ' + supply };
}

// Keep only a position in the previous browser entry. Never cache source text,
// source IDs, decisions or recipient-specific URLs across a permission check.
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
  const Icon = part === 'request' ? Search : part === 'offer' ? (item.labels?.notation === 'plural' ? Boxes : Users) : Sparkles;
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
          <span className="sf-junction"><Sparkles size={17} aria-hidden /></span>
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

export function Explorer({ id, items, list, setList, focusFromFeed, onSelect, compact = false, goal, gaps=[],filter,filtered }: {
  goal?:Goal; gaps?:Gap[]; filter?:(point:Gap|Suggestion)=>void; filtered?:boolean;
  compact?: boolean;
  focusFromFeed?: Focus; onSelect?: (focus: Focus) => void;
  id: string; items: Suggestion[]; list: boolean; setList: (state: boolean) => void;
}) {
  const { key } = useLocation();
  const [restore] = useState(() => lastExit?.key === key ? lastExit : undefined);

  const restored = goal && restore && !restore.list ? orderedNeeds(items,gaps)[restore.index] : undefined;
  const [localFocus, setFocus] = useState<Focus>({
    pair: restored ? identity(restored) : items.length && !goal ? pairKey(items[restore?.index ?? 0] ?? items[0]) : '', part: restore?.part ?? 'match',
  });
  const focus = focusFromFeed ?? localFocus;
  const root = useRef<HTMLDivElement>(null);
  const index = items.findIndex(item => pairKey(item) === focus.pair);
  const active = Math.max(index, 0);
  const quiet=compact && focusFromFeed?.pair==='';
  const part = index < 0 ? 'match' : focus.part;
  function remember(i:number,target:string) {
    savePosition({key,scroll:window.scrollY,dock:root.current?.closest('.sf-companion')?.scrollTop??0,
      index:i,part:focus.part,target,list});
  }
  useEffect(() => {
    if (!restore || lastExit!==restore) return;
    const frame=requestAnimationFrame(()=>{
      const node=root.current;
      if (!node || !consumePosition(restore)) return;
      const row=restore.target==='goal'?node:node.querySelectorAll('.sf-detail')[list?restore.index:0];
      const link=row?.querySelector<HTMLElement>(`[data-exit="${restore.target}"]`);
      const aside=node.closest('.sf-companion');
      if(aside)aside.scrollTop=restore.dock;
      window.scrollTo({top:restore.scroll,behavior:'instant'});
      link?.focus({preventScroll:true});
    });
    return ()=>cancelAnimationFrame(frame);
  },[restore,list]);
  if(goal) return <div ref={root}><PurposeField id={id} compact={compact} goal={goal} gaps={gaps} items={items}
    list={list} setList={setList} focus={focusFromFeed??(localFocus.pair?localFocus:undefined)}
    select={next=>{setFocus(next);onSelect?.(next)}} onExit={remember} filter={filter} filtered={filtered}/></div>;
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

export function SynergyField({ id, appId }: { id: string; appId: string }) {
  const { key } = useLocation();
  const [list, setList] = useState(() => lastExit?.key === key && lastExit.list);
  const { data, issue, reload } = useSynergyField(id);
  const canConfigure = useSynergySettingsAvailable(id,true);
  const [settings,setSettings] = useState(false);
  const items = data?.proposal ? [data.proposal, ...(data.others ?? [])] : [];
  return (
    <div className="sf-shell">
      <div className="sf-title">
        <h1>Field</h1>
        <div className="flex flex-wrap items-center gap-2">
          {canConfigure && <Button type="button" variant="ghost" size="sm" onClick={()=>setSettings(true)}>Goals &amp; purpose</Button>}
          <Link to={`/apps/${appId}?section=tracks`}>App details <ChevronRight size={16} aria-hidden /></Link>
        </div>
      </div>
      {settings && canConfigure && <SynergySettings key={id} id={id} close={()=>setSettings(false)} />}
      {issue ? <div className="sf-empty" role="status">{issue}
        {!issue.includes('Retrying') && <button type="button" onClick={reload}>Try again</button>}
      </div> : !data?.enabled ? (
        <p className="sf-empty" role="status">{data ? 'The Field is inactive in this workspace.' : 'Opening Field…'}</p>
      ) : (
        <section aria-label="Synergy Field">
          {items.length || data.goal ? <Explorer goal={data.goal} gaps={data.gaps} id={id} items={items} list={list} setList={setList} /> : <p className="sf-empty" role="status">No suggested connections to show.</p>}
        </section>
      )}
    </div>
  );
}
