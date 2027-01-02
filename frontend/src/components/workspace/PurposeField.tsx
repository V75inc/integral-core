import { SynergyIcon } from '../../lib/synergyIdentity';
import { PageSearchInput } from '../ui/FilterBar';
import { Fragment, useId, useLayoutEffect, useRef, useState } from 'react';
import { InsightListItem } from './InsightListItem';
import { InsightBrief } from './InsightBrief';
import { InsightOutcome, InsightSources } from './InsightEvidence';
import { Text } from '../../ui';
import { counterpoint, insightBrief, insightText, observation } from './insightVoice';
import { InsightQuestions } from './InsightQuestions';
import { Link, useLocation } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, Briefcase, Clock3, ChevronDown, ChevronLeft, ChevronRight, FileText, GraduationCap, HeartHandshake, Laptop, List, MapPin, MessageCircle, Network, ScanBarcode, Presentation, Users, Wifi } from 'lucide-react';
import { discoveryStatus, ReviewActions, type Goal, type Gap, type Suggestion } from './Synergy';
import { FollowThrough } from './FollowThrough';
import type { Focus } from './SynergyField';
import { FieldNetwork } from './FieldNetwork';
import { pairKey } from './fieldHome';
import './PurposeField.css';

type Point = Suggestion | Gap;
export const identity = (point:Point) => 'offer' in point ? pairKey(point) : point.request;
// Projection supplies only a local icon token for the permitted point.
const symbols = new Map([
  ['education',GraduationCap],['computer',Laptop],['network',Wifi],['work',Briefcase],
  ['presentation',Presentation],['scan',ScanBarcode],['document',FileText],['people',Users],
]);
const sourceCaption = (p:Suggestion) => p.available == null ? p.offerTitle : p.offerTitle+' · '+p.available+' offered';
const stage = (p:Point) => {
  if (!('offer' in p)) return p.requested === null ? 'Unpaired' : 'Open need';
  if (p.progress?.stage==='dismissed') return 'Passed';
  if (p.progress?.stage==='observed') return 'Reported';
  if (p.progress?.stage==='committed') return 'Coordinating';
  if (p.action==='held') return 'Held privately';
  if (p.progress && p.available !== null && p.progress.target>p.available) return 'Short by '+(p.progress.target-p.available);
  return p.historical ? 'Earlier suggestion' : 'Suggested';
};

export function orderedNeeds(items:Suggestion[],gaps:Gap[],discovery?:string):Point[] {
  // Current findings precede earlier ones. Opaque source IDs are not a relevance score.
  if(discovery) return [...items,...gaps];
  return [...items,...gaps].sort((a,b)=>a.request.localeCompare(b.request));
}

function position(i:number,count:number) {
  // Leave the whole caption below each endpoint clear of the connecting line.
  if(count<=2) return [count===1?50:(i?75:25),55];
  const a=(i/count)*Math.PI*2-Math.PI/2;
  return [50+Math.cos(a)*36,47+Math.sin(a)*35];
}

// Deterministic sensitivity check for a pair of same-day intervals. Changing the
// assumption only recomputes this view. It cannot edit records or issue a command.
function TimingCheck({first,second}:NonNullable<Suggestion['comparison']>) {
  const [shifted,setShifted]=useState(false);
  const shift=first[1]-second[0];
  if(![...first,...second].every(n=>Number.isInteger(n)&&n>=0&&n<1440)
    || first[0]>=first[1] || second[0]>=second[1] || shift<=0 || second[1]<=first[0])return null;
  const offset=shifted?shift:0;
  const minutes=Math.max(0,Math.min(first[1],second[1]+offset)-Math.max(first[0],second[0]+offset));
  return <details className="sf-basis sf-check">
    <summary>Test the timing assumption</summary>
    <p>What if the second clock was {shift} minutes slow? This comparison leaves both logs unchanged.</p>
    <div className="sf-switch" role="group" aria-label="Compare clock readings">
      <button type="button" aria-pressed={!shifted} onClick={()=>setShifted(false)}>As recorded</button>
      <button type="button" aria-pressed={shifted} onClick={()=>setShifted(true)}>{shift} min offset</button>
    </div>
    <p role="status" aria-live="polite">{minutes
      ? <><strong>{minutes} minutes in common.</strong> Check both clocks before relying on the overlap.</>
      : <><strong>No overlap under this assumption.</strong> The timing no longer supports this explanation. Check a different cause.</>}</p>
  </details>;
}

export function PurposeField({id,compact,goal,gaps,items,focus,list,setList,select,onExit,filter,filtered,sourceCount,inspecting=true,unlinked=false,initialLens,initialSearch,openInsights,reviewOpen=false}: {
  id:string;compact:boolean;goal:Goal;gaps:Gap[];items:Suggestion[];focus?:Focus;list:boolean;setList:(v:boolean)=>void;
  select:(next:Focus)=>void;onExit:(index:number,target:string,lens?:number,search?:string,reference?:string)=>void;
  sourceCount?:(p:Point)=>number;unlinked?:boolean;initialLens?:number;initialSearch?:string;openInsights?:string[];reviewOpen?:boolean;
  filter?:(point:Point)=>void;filtered?:boolean;inspecting?:boolean;
}) {
  const {key}=useLocation();
  const labels=goal.labels;
  const outcomes=goal.discovery && goal.outcomes && (goal.outcomes.length>1 || !!goal.outcomeIds) ? goal.outcomes : undefined;
  const [cursor,setCursor]=useState<string|undefined>(()=>initialLens===undefined ? undefined : items.filter(p=>p.goalIndex===initialLens).map(identity)[0]);
  const [emptyGoal,setEmptyGoal]=useState<number|undefined>(initialLens);
  const outcomeFor=(p:Point)=>'offer' in p && p.goalIndex!==undefined ? outcomes?.[p.goalIndex] : undefined;
  const network=!!outcomes || Boolean(goal.discovery && !gaps.length && items.length>1 && items.every(p=>p.purpose==='discover.v1'));
  const [zoom,setZoom]=useState<number|undefined>(initialLens);
  const groups=outcomes?.map((_,i)=>items.filter(p=>p.goalIndex===i));
  const ordered=groups?.flat()??items;
  const tracks=goal.scope?.tracks;
  const overallContext=tracks ? tracks+' approved '+(tracks===1?'Track':'Tracks') : goal.scope?.excerpts ? goal.scope.excerpts+' approved excerpts' : '';
  const mission=Boolean(goal.intent && !goal.target && !goal.selected);
  const warning=goal.discovery && ['stale','daily_limit','budget','unavailable','pending'].includes(goal.discovery);
  const review = !compact && !items.length && goal.discovery === 'no_match' ? goal.review : undefined;

  const GoalHeading = compact ? 'h3' : 'h2';

  const measured=labels?.unit !== null;
  const SourceIcon=measured ? HeartHandshake : FileText;
  const goalId=useId();
  const detailId=useId();
  const [goalOpen, setGoalOpen]=useState(reviewOpen && !!overallContext);
  const points:Point[]=orderedNeeds(items,gaps,goal.discovery);
  const status = goal.discovery && (!points.length || warning) && !review
    ? goal.discovery === 'daily_limit' && goal.review
      ? 'Showing the last completed review. New entries wait until 00:00 UTC.'
      : discoveryStatus(goal.discovery)
    : undefined;
  const [search,setSearch]=useState(initialSearch??'');
  const scope=JSON.stringify([id,goal.path,list]);
  const [searched,setSearched]=useState(scope);
  if (scope!==searched) {setSearch('');setSearched(scope)}
  // Query only this viewer's current projection. Never index entry bodies or cache withdrawn results.
  const terms=search.trim().toLowerCase().split(/\s+/);
  const visible=list && goal.discovery && search.trim() ? points.filter(p=>{
    const detail='offer' in p?[p.offerTitle,observation(p),p.uncertainty,p.countercheck,p.nextDecision,...(p.evidence??[])]:[];
    const text=[outcomeFor(p),p.requestTitle,p.resource,...detail].join(' ').toLowerCase();
    return terms.every(term=>text.includes(term));
  }):points;
  const readingGoal = compact && focus?.part === 'match' && focus.pair === goal.path;
  const selected=points.find(p=>identity(p)===focus?.pair);
  const detail=inspecting && (!goalOpen || outcomes) ? selected : undefined;
  // Keep only a key across refreshes. Never keep a removed explanation in local state.
  const empty=emptyGoal!==undefined && groups?.[emptyGoal]?.length===0 && !selected;
  const neutral=unlinked && !list;
  const activePair=neutral ? undefined : selected && 'offer' in selected ? selected :
    empty ? undefined : ordered.find(point=>identity(point)===cursor)??ordered[0];
  const current=neutral ? -1 : activePair?.goalIndex ?? (empty ? emptyGoal! : 0);
  // Keep a local inspection inside this projection. Following a different
  // Feed row or losing a source must never leave an obsolete lens on screen.
  if (zoom!==undefined && zoom!==current) setZoom(undefined);
  const lens=outcomes && !list && zoom===current ? zoom : undefined;
  const outcomeState=lens!==undefined ? goal.outcomeStates?.[lens]??goal.discovery : goal.discovery;
  const latest=goal.outcomeReviews ? (lens===undefined ? undefined : goal.outcomeReviews[lens]) : goal.review;
  const scopedTracks=lens===undefined ? undefined : goal.guidance?.[lens]?.context?.length;
  const context=scopedTracks ? scopedTracks+(scopedTracks===1?' selected source':' selected sources') : overallContext;
  const reviewCount=latest?.sources.length;
  const cycle=lens!==undefined && groups ? groups[lens] : ordered;
  const displayed:Point[]=list ? visible : detail && !neutral ? [detail] : [];
  const graph=useRef<HTMLDivElement>(null);
  const [inspection,inspect]=useState<string>();
  const [width,setWidth]=useState(0);
  useLayoutEffect(()=>{
    const el=graph.current;
    if(!el)return;
    const observer=new ResizeObserver(()=>setWidth(el.clientWidth));
    observer.observe(el);setWidth(el.clientWidth);return ()=>observer.disconnect();
  },[]);
  const rows=points.length>6 || (width<385 && points.length>4);
  const sparse=points.length<=2;
  const single = Boolean(!outcomes && goal.discovery && points.length===1 && items[0]?.requestTitle && items[0]?.offerTitle && width>=240);
  const spoken=(single || network) && !measured && !list && !goal.controlled && activePair?.purpose==='discover.v1';
  const height=single ? (width>=740 ? 332 : width>=400 ? 272 : 246) : sparse ? (width>=740 ? 304 : 252) : rows ? 100*Math.ceil(points.length/2)+113 : Math.min(510,Math.max(322,width*.6));
  const at=(i:number)=>rows?[i%2?75:25,(94+100*Math.floor(i/2))*100/height]:position(i,points.length);
  const origin=rows?[50,29*100/height]:[50,sparse?20:47];
  // A sparse pair has room for independent targets and their original titles.
  const spread = single ? Math.min(230,Math.round(width*.245)) : width>=740 ? 46 : width>=440 && !rows ? 32 : compact && sparse && width>=300 ? 28 : 0;
  function preview(item:Suggestion|undefined, goalLens?:number) {
    inspect(undefined);setGoalOpen(false);
    setCursor(item && identity(item));
    select({pair:item ? identity(item) : '',part:'match',preview:true,lens:goalLens});
  }
  const clear=()=>preview(activePair,lens);
  function browse(item:Suggestion) {
    preview(item,item.goalIndex===lens ? lens : undefined);setEmptyGoal(undefined);
    if (!compact && (width < 520 || (outcomes?.length??0)>3)) reveal('.sf-insight');
    if (compact) {const panel=graph.current?.closest('.sf-companion');if(panel)panel.scrollTop=0;}
  }
  function move(step:number) {
    const here=activePair ? cycle.indexOf(activePair) : step>0 ? -1 : 0;
    browse(cycle[(here+step+cycle.length)%cycle.length]);
  }
  const focusHub=()=>graph.current?.querySelector<HTMLButtonElement>('.sf-hub[aria-pressed=true], .sf-hub:not([aria-pressed])')?.focus({preventScroll:true});
  function focusGoal(index:number) {
    const first=groups?.[index]?.[0];
    const choice=activePair?.goalIndex===index ? activePair : first;
    preview(choice,index);
    setEmptyGoal(choice ? undefined : index);
    setZoom(index);
    requestAnimationFrame(focusHub);
  }
  function overview() {
    preview(activePair);setZoom(undefined);
    requestAnimationFrame(focusHub);
  }
  function reveal(selector:string) {
    // Keep the graph in view when possible. Do not scroll to the end of a long explanation.
    requestAnimationFrame(()=>{
      const node=graph.current?.querySelector<HTMLElement>(selector);
      if (!node) return;
      const panel=compact && node.closest<HTMLElement>('.sf-companion');
      if (!panel) {node.scrollIntoView?.({block:'nearest',behavior:'instant'});return;}
      // The document owns the Feed's smooth scroll. A scrollIntoView on the
      // sticky companion would cancel that travel halfway to a distant row.
      const bounds=panel.getBoundingClientRect();
      const target=node.getBoundingClientRect();
      const room=Math.max(0,Math.min(window.innerHeight,bounds.bottom)-bounds.top);
      if (target.bottom>bounds.top+room) panel.scrollTop+=Math.min(target.top-bounds.top,target.bottom-bounds.top-room+10);
      else if (target.top<bounds.top) panel.scrollTop+=target.top-bounds.top;
    });
  }
  function toggleGoal() {
    if (!context) return;
    setGoalOpen(!goalOpen);
    if (!goalOpen) reveal('.sf-mission .sf-goal-name, .sf-mission .sf-intentions > div:first-child, .sf-mission > p, .sf-review-details > summary');
  }
  const choose=(point:Point,fromList=false,part:'request'|'offer'|'match'='request')=>{
    setGoalOpen(false);
    setCursor(identity(point));setEmptyGoal(undefined);
    const inside=lens!==undefined && 'offer' in point && point.goalIndex===lens;
    select({pair:identity(point),part,...(inside ? {lens} : {})});
    if(!fromList) reveal(part==='match' ? '.sf-selected .sf-references a, .sf-selected .sf-copy > p, .sf-selected .sf-basis > summary, .sf-selected .sf-sources:not(.sf-references)' :
      '.sf-selected .sf-chosen, .sf-selected .sf-copy > p, .sf-selected .sf-basis > summary, .sf-selected .sf-sources:not(.sf-references)');
    if(fromList){
      setList(false);
      requestAnimationFrame(()=>graph.current?.querySelector<HTMLButtonElement>('.sf-star[aria-pressed=true],.sf-branch[aria-pressed=true]')?.focus());
    }
  };
  function reviewLink(source:string,i:number) {
    const target='review-'+i;
    return {'data-exit':target,state:{fieldReturn:key},onClick:()=>onExit(activePair?points.indexOf(activePair):-1,target,lens,search,source)};
  }
  const outside=activePair && sourceCount?.(activePair)===0;
  const forward=network && cycle.length>1 && !list && (!goalOpen || outcomes) && <div className="sf-cycle" role="group" aria-label="Explore insights">
    <button type="button" aria-label="Previous insight" onClick={()=>move(-1)}><ChevronLeft size={17} aria-hidden/></button>
    <span>{activePair ? (cycle.indexOf(activePair)+1)+' / '+cycle.length : '—'}</span>
    <button type="button" aria-label="Next insight" onClick={()=>move(1)}><ChevronRight size={17} aria-hidden/></button>
  </div>;
  const fitControls=compact && width>=360;
  const tally=outcomes && (lens!==undefined ? 'Outcome '+(lens+1) :
    outcomes.length+(outcomes.length===1?' outcome':' outcomes')+(ordered.length ? ' · '+ordered.length+(ordered.length===1?' insight':' insights') : ''));
  const guidance=context && <>
        {(outcomes??[goal.title]).map((outcome,i)=>{
          if (lens!==undefined && lens!==i) return null;
          const guidance=goal.outcomeIds ? goal.guidance?.[i] : goal.guidance?.find(g=>g.outcome===outcome);
          const note=guidance??(i===0?goal:undefined);
          return <div key={goal.outcomeIds?.[i]??outcome}>
            {outcomes && <p className="sf-goal-name" data-current={current===i}>
              <span className="sf-number">{i+1}</span>{goal.goalPaths?.[i]
                ? <Link to={goal.goalPaths[i]} className="hover:underline focus-visible:ring-2">{outcome} <ArrowUpRight aria-hidden size={14} className="inline" /></Link>
                : outcome}
            </p>}
            {!outcomes && goal.goalPaths?.[i] && <Link to={goal.goalPaths[i]} className="text-sm text-[var(--link)] hover:underline focus-visible:ring-2">Open outcome <ArrowUpRight aria-hidden size={14} className="inline" /></Link>}
            {(note?.priorities || note?.measure || guidance?.context?.length || (i===0 && goal.target)) && <dl className="sf-intentions" data-scoped={!!guidance?.context?.length}>
              {guidance?.context?.length ? <div><dt>Context</dt><dd>{guidance.context.join(' · ')}</dd></div> : null}
              {guidance?.guardrails?.map((rule,index)=><div key={index}><dt>Guardrail {index+1}</dt><dd>{rule}</dd></div>)}
              {note?.priorities && <div><dt>What matters</dt><dd>{note.priorities}</dd></div>}
              {note?.measure && <div><dt>Signs of progress</dt><dd>{note.measure}</dd></div>}
              {i===0 && goal.target && <div><dt>Target</dt><dd>{goal.target}</dd></div>}
            </dl>}
          </div>;
        })}
        {!outcomes && !mission && goal.intent && <p><strong>Purpose</strong> · {goal.intent}</p>}
        {!goal.outcomeIds && goal.focus && <p><strong>Intent and boundaries</strong> · {goal.focus}</p>}
        <details className="sf-basis sf-review-details" open={reviewOpen || undefined}>
          <summary><span>{reviewCount!==undefined ? reviewCount + (reviewCount === 1 ? ' entry reviewed' : ' entries reviewed') : 'Review details'} · {context}</span></summary>
          {goal.followUp !== undefined && <p><strong>DeepSeek V4.1 Flash</strong> · {goal.reviewsLeft === 0
            ? 'Reviews resume at 00:00 UTC while access remains active.'
            : goal.followUp ? 'Checking for contradictions' : 'Watching for new evidence'}</p>}
          {latest && <p><strong>Last review</strong> · {latest.candidates} possible {latest.candidates===1?'connection':'connections'} identified.
            {latest.checked && ' A second pass checked the supporting evidence and looked for contradictions.'}</p>}
          <p>{goal.controlled ? 'This example compares two recorded intervals. No AI was called and no action was taken.' : tracks ? 'New evidence can reopen an earlier question. Synergy checks a proposed connection against the other permitted observations in that review.' : 'Only the approved excerpts are reviewed.'} Suggestions leave the decision with you.</p>
          {goal.ongoing && <p>Ongoing review · No daily limit. Checks for changes use no model calls.</p>}
          {goal.reviewsLeft !== undefined && <p><strong>Daily review limit</strong> · {goal.reviewsLeft === 0
            ? 'No reviews left today.'
            : <>{goal.reviewsLeft} {goal.reviewsLeft===1?'review':'reviews'} left until 00:00 UTC.</>} Each review can use up to two calls. Local checks for changes use none.</p>}
          {goal.followUp !== undefined ? <p>Ollama Cloud reviews eligible entries with titles up to 130 characters and text up to 640 characters. Attachments and source metadata stay local. Use fictional information here.</p> : tracks && <p>To revisit an earlier insight, ask the workspace assistant what Synergy has found about your topic.</p>}
          {latest && <div className="sf-related" aria-label="Entries in the last review" role="group">
            {latest.sources.map((source,i)=><Link key={source.path} to={source.path} {...reviewLink(source.path,i)}>
              <span>Reviewed</span><span>{source.title} <ArrowUpRight size={14} aria-hidden/></span>
            </Link>)}
          </div>}
        </details>
  </>;
  return <div className="sf-ecosystem" data-compact={compact} data-lens={lens} data-parallel={network} ref={graph} onKeyDown={e=>{
    if (e.key==='Escape' && goalOpen && !e.defaultPrevented) {
      e.preventDefault();
      setGoalOpen(false);
      graph.current?.querySelector<HTMLElement>('.sf-goals-toggle, details.sf-mission > summary')?.focus();
      return;
    }
    if(e.key==='Escape' && !list && !e.defaultPrevented){
      if (lens!==undefined && !detail && !goalOpen) overview();
      else {clear();focusHub();}
    }
  }}>
    <header className="sf-purpose">
      <GoalHeading className="sf-objective">
        {lens!==undefined && <button type="button" className="sf-all" onClick={overview}><ArrowLeft aria-hidden size={16}/>All outcomes</button>}
        {outcomes ? context ? <button type="button" className="sf-goals-toggle" aria-expanded={goalOpen}
          aria-controls={goalId} onClick={toggleGoal} aria-label={tally+' · Outcome details'}>
          <span>{tally}</span><ChevronDown size={15} aria-hidden/>
        </button> : tally : mission ? goal.title : (
          <Link aria-current={readingGoal || undefined} data-exit="goal" to={goal.path} onClick={()=>onExit(0,'goal')}>
            {goal.title}<ArrowUpRight size={17} aria-hidden />
          </Link>
        )}
      </GoalHeading>
      {fitControls && forward}
      {points.length>0 && <div className="sf-switch" role="group" aria-label="Field view">
        <button type="button" title="Map" aria-label="Map" aria-pressed={!list} onClick={()=>setList(false)}>
          <Network size={17} aria-hidden/><span>Map</span>
        </button>
        <button type="button" title="List" aria-label="List" aria-pressed={list} onClick={()=>{setZoom(undefined);setList(true)}}>
          <List size={18} aria-hidden/><span>List</span>
        </button>
      </div>}
    </header>
    {context && (outcomes
      ? <div className="sf-copy sf-mission" id={goalId} hidden={!goalOpen}>{guidance}</div>
      : <details className="sf-copy sf-mission sf-basis" id={goalId} open={goalOpen}>
          <summary onClick={event=>{event.preventDefault();toggleGoal()}}>Outcome details</summary>
          {guidance}
        </details>)}
    {!list && network && <FieldNetwork compact={compact} labels={outcomes??[goal.title]} items={ordered} width={width}
      active={activePair} current={current} lens={lens} focus={focus} detailId={detailId}
      detail={detail===activePair ? activePair : undefined}
      goalOpen={goalOpen} goalId={goalId} states={goal.outcomeStates} awaiting={['waiting','pending','daily_limit'].includes(outcomeState??'')}
      overview={lens!==undefined ? overview : toggleGoal} zoom={focusGoal}
      choose={(item,part)=>choose(item,false,part)}/>}
    {!list && !network && points.length>0 && <div className="sf-map sf-constellation" data-rows={rows} data-sparse={sparse} data-single={single} role="group" aria-label="Outcome and related entries" style={{height}}>
      <svg className="sf-edges" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
        {points.map((p,i)=>{
          const [x,y]=at(i);
          const path=rows?
            'M50 '+origin[1]+' V'+(y-7)+' Q50 '+y+' '+(x===75?56:44)+' '+y+' H'+x:
            sparse ? 'M50 '+origin[1]+' Q50 39 '+x+' '+y:
            'M50 47 Q'+((x+50)/2+(47-y)*.19)+' '+((y+47)/2+(x-50)*.19)+' '+x+' '+y;
          return <Fragment key={identity(p)}>
            <path d={path} data-active={p===selected} data-open={!('offer' in p)} />
            <path d={path} className="sf-path-hit" onClick={()=>{
              // Delegate to the same control as the keyboard path so Escape and Tab
              // stay inside this connection even when the SVG itself was clicked.
              const button=graph.current?.querySelector<HTMLButtonElement>(`[data-edge-control="${i}"]`);
              button?.focus({preventScroll:true});
              button?.click();
            }} />
          </Fragment>;
        })}
      </svg>
      <button className="sf-hub" aria-current={readingGoal || undefined} style={{left:origin[0]+'%',top:origin[1]+'%'}} aria-label={context ? 'Outcome details' : 'Show outcome overview'}
        aria-controls={context ? goalId : undefined} aria-expanded={context ? goalOpen : undefined}
        title={context ? 'Outcome details' : goal.title} onClick={toggleGoal}><SynergyIcon aria-hidden size={25}/></button>
      {points.map((p,i)=>{
        const [x,y]=at(i);const Glyph=symbols.get(p.marker ?? '') ?? (measured?Users:FileText);
        const offset='offer' in p ? spread : 0;
        const offerActive=Boolean(offset && selected===p && focus?.part==='offer');
        return <Fragment key={identity(p)}>
          {offset>0 && <button type="button" className="sf-potential" data-edge-control={i} data-on={p===selected}
            aria-label={'Inspect connection: '+p.resource} aria-controls={detailId} aria-expanded={detail===p}
            style={{left:x+'%',top:y+'%',width:Math.max(44,2*offset)}}
            onClick={()=>choose(p,false,'match')} />}
          <button className="sf-branch" type="button" data-edge-control={offset ? undefined : i}
            style={{left:`calc(${x}% - ${offset}px)`,top:y+'%'}} aria-pressed={p===selected && (!offset || focus?.part==='request')} aria-controls={detailId} aria-expanded={detail===p} data-stage={stage(p)}
            aria-label={p.resource+' · '+stage(p)+' · '+p.requestTitle} onClick={()=>choose(p)}>
            <span className="sf-glyph"><Glyph size={20} aria-hidden/></span>
            {single ? <span className="sf-caption"><strong>{p.requestTitle}</strong></span>
              : <span className="sf-caption" style={{marginLeft:2*offset}}><strong>{p.resource}</strong>
                <small>{stage(p)}</small></span>}
          </button>
          {offset>0 && 'offer' in p && <button type="button" className="sf-branch sf-supply"
            style={{left:`calc(${x}% + ${offset}px)`,top:y+'%'}} aria-pressed={offerActive} aria-controls={detailId} aria-expanded={detail===p}
            aria-label={sourceCaption(p)+' · '+p.resource}
            title={sourceCaption(p)} onClick={()=>choose(p,false,'offer')}>
            <span className="sf-glyph"><SourceIcon size={19} aria-hidden/></span>
            {single && <span className="sf-caption"><strong>{p.offerTitle}</strong></span>}
          </button>}
        </Fragment>;
      })}
    </div>}
    {goal.controlled && <p className="sf-demo"><strong>Fictional example</strong> · Live AI off</p>}
    {review && <section aria-label="Latest review" className="sf-copy mt-4">
      <h2 role="status">{review.retired ? 'Previous suggestion withdrawn' :
        review.checked ? 'No suggestion survived review' : 'No connection found in this review'}</h2>
      {review.retired && <>
        <p><strong>Reconsidered</strong> · {review.retired.title}</p>
        <p><strong>Earlier test</strong> · {review.retired.test}</p>
      </>}
      <p>{review.checked ?
        <>DeepSeek found {review.candidates} possible {review.candidates===1?'connection':'connections'}. After a second look at the evidence, it recommended none.</>
        : 'Synergy will check again when the evidence changes.'}</p>
      <div className="sf-related mt-3">
        {review.sources.map((source,i)=><Link key={source.path} to={source.path} {...reviewLink(source.path,i)}>
          <span>{source.added?'New evidence':'Reviewed'}</span>
          <span>{source.title} <ArrowUpRight size={14} aria-hidden/></span>
        </Link>)}
      </div>
    </section>}
    {neutral && (!goalOpen || outcomes) && points.length>0 && <p className="sf-neutral" role="status">No connection identified yet. Select a point to explore the Field.</p>}
    {!list && neutral && !fitControls && forward}
    {!list && !neutral && network && ((outcomes && !goalOpen) || (!fitControls && forward)) && <div className="sf-finding sf-lead">
      {outcomes && !goalOpen && <InsightOutcome title={outcomes[current]} number={current+1}>
        {!activePair && <small>
          {['waiting','pending','daily_limit'].includes(outcomeState??'') ? 'Awaiting review' : 'No suggestion yet'}
        </small>}
      </InsightOutcome>}
      {!fitControls && forward}
    </div>}
    {spoken && activePair && (!goalOpen || outcomes) && (
      <div className="sf-finding" aria-live="polite">
        <h2 className="sr-only">{stage(activePair)} · {activePair.resource}</h2>
        <InsightBrief text={insightText(activePair)} pair={identity(activePair)}
          controls={detailId} outside={outside && !detail} expanded={!!detail}
          toggle={()=>detail ? clear() : choose(activePair,false,focus?.part ?? 'match')} />
      </div>
    )}
    {outside && (!spoken || detail) && !list && (!goalOpen || outcomes) && <p className="sf-outside">
      {detail ? 'These sources are outside the current feed.' :
        <button type="button" onClick={()=>choose(activePair,false,'match')}>View sources outside this feed <ChevronDown aria-hidden size={15}/></button>}
    </p>}
    {!list && !neutral && single && !spoken && !goalOpen && (
      <h2 className="sf-finding">
        <button className="sf-peek" type="button" aria-controls={detailId} aria-expanded={!!detail}
          onClick={()=>detail ? clear() : choose(items[0],false,focus?.part ?? 'match')}>
          <span>{stage(items[0])}</span>
          <strong>{items[0].resource}</strong>
          <ChevronDown size={17} aria-hidden />
        </button>
      </h2>
    )}
    {!list && !neutral && !network && !single && points.length > 0 && !detail && !goalOpen &&
      <p className="sf-overview">Select a point to explore its sources.</p>}
    {list && goal.discovery && points.length>0 && <div className="sf-insight-search relative my-2">
      <PageSearchInput value={search} onChange={setSearch} placeholder="Search connections and evidence"/>
    </div>}
    {list && points.length>0 && visible.length===0 && <p className="sf-empty" role="status">No matching connections in this Field.</p>}
    <div id={detailId} className={list?'sf-list':'sf-selected'}>
      {displayed.map(p=>{
        const index=points.indexOf(p);
        const item='offer' in p?p:null;
        const exit=(target:string)=>onExit(index,target,lens,search);
        const related=item && network ? items.filter(other=>other!==item && [other.request,other.offer].some(path=>path===item.request || path===item.offer)) : [];
        const target=item?.progress?.target??p.requested;
        const checking=inspection===identity(p);
        const references=item?.purpose==='discover.v1' && !goal.controlled;
        const questions=references && !item.conversation;
        const listInsight=list && references && !measured;
        const brief=listInsight ? insightBrief(item) : undefined;
        const reason=brief?.summary ?? (item ? insightText(item) : 'No related entry yet. Check the original source.');
        const checks=[brief?.question, item && counterpoint(item), questions && item.countercheck ? undefined : item?.nextDecision]
          .filter((text,i,all):text is string=> Boolean(text && !reason.includes(text) && all.indexOf(text)===i));

        const supporting = <>
            <div className={references?'sf-references':'sf-sources'} role="group" aria-label="Sources">
              {references ? <InsightSources item={item} selected={list ? undefined : focus?.part}
                navigation={part => ({ state:{fieldReturn:key}, 'data-exit':part, onClick:()=>exit(part) })} /> : <>
              <Link state={{fieldReturn:key}} data-exit="request" className={!list && focus?.part==='request'?'sf-chosen':undefined} to={p.request} onClick={()=>exit('request')}>{network && p.requestTitle ? p.requestTitle : labels?.left ?? 'Request'} <ArrowUpRight size={14} aria-hidden/></Link>
              {item && <Link state={{fieldReturn:key}} data-exit="offer" className={!list && focus?.part==='offer'?'sf-chosen':undefined} to={item.offer} onClick={()=>exit('offer')}>{network && item.offerTitle ? item.offerTitle : labels?.right ?? 'Offer'} <ArrowUpRight size={14} aria-hidden/></Link>}
              </>}
              {item?.conversation && <Link className="sf-chat" data-exit="chat" state={{notice:item.message}} to={'/agent?thread='+encodeURIComponent(item.conversation)} onClick={()=>exit('chat')}><MessageCircle size={16} aria-hidden/>Open in Chat</Link>}
            </div>
            {references && checks.length>0 &&
              <Text as="p" variant="body" tone="muted" className="sf-checks">{checks.join(' ')}</Text>}
            {related.length>0 && <div className="sf-crosslinks">
              <p>Other insights using the same evidence</p>
              {related.map(other=><button type="button" key={identity(other)} onClick={()=>{
                setZoom(undefined);choose(other,list,'match');
              }}>{outcomeFor(other) ? 'Outcome '+(other.goalIndex!+1)+' · ' : ''}{other.resource}<ChevronRight size={16} aria-hidden/></button>)}
            </div>}
            {questions &&
              <InsightQuestions item={item} goal={outcomeFor(item)??goal.title} />}
            {item?.related?.length && goal.controlled ? <div className="sf-related">
              {item.related.map(ref=><Link key={ref.kind} to={ref.path} data-exit={ref.kind} onClick={()=>exit(ref.kind)}>
                <span>{ref.kind}</span><span>{ref.title} <ArrowUpRight size={14} aria-hidden/></span>
              </Link>)}
            </div>:null}
            <div className="sf-decide">
              {item?.progress && <button aria-expanded={checking} onClick={e=>{
                const panel=e.currentTarget.closest('article');
                inspect(checking?undefined:identity(p));
                if(!checking) requestAnimationFrame(()=>panel?.querySelector('.sf-follow')?.scrollIntoView({block:'nearest'}));
              }}>{checking?'Close follow-up':'Follow up'}</button>}
              {filter && sourceCount?.(p)!==0 && <button aria-pressed={!!filtered} onClick={()=>filter(p)}>{filtered?'All entries':sourceCount?.(p)===1?'Show linked entry':'Show linked entries'}</button>}
              {!list && <button onClick={()=>{
                clear();
                const aside=graph.current?.closest('.sf-companion');
                if (compact && aside)aside.scrollTop=0;
                focusHub();
              }}>Close details</button>}
            </div>
            {item?.progress && item.available !== null && checking && <>
              <FollowThrough key={item.progress.reference} workspace={id} progress={item.progress} resource={p.resource} available={item.available}/>
              <ReviewActions id={id} item={item}/>
            </>}
            {item && !item.progress && <ReviewActions id={id} item={item}/>}
        </>;
        if (listInsight) return <div className="sf-insight-row" key={identity(p)}>
          <InsightListItem item={item} summary={reason} outcome={outcomeFor(p)} query={search.trim().toLowerCase()}
            initiallyOpen={!!openInsights?.includes(identity(p))} showOnMap={()=>choose(p,true,'match')}>
            {supporting}
          </InsightListItem>
        </div>;

        return <div key={identity(p)}>
          {list && <button className="sf-locate" onClick={()=>choose(p,true)}><MapPin size={16} aria-hidden/>Show on map</button>}
          <article className="sf-detail" data-brief={spoken || undefined}>
            <div className="sf-copy">
              {list && outcomeFor(p) && <p className="sf-for-goal">{outcomeFor(p)}</p>}
              {(list || (!single && (!goal.discovery || !item))) &&
                <h2>{goal.discovery && item?.countercheck ? p.resource : p.requestTitle}</h2>}
              {!spoken && <p>{!measured ? reason : item ? item.offerTitle+' · '+item.available+' offered for '+target+' needed. '+(item.progress?.advice??labels?.question ?? 'Confirm availability and timing with the contributor.') :
                'Seeking '+target+' · '+p.resource+'. Check the original request or discuss an alternative with the team.'}</p>}
              {!references && checks.length>0 && <p className="sf-checks">{checks.join(' ')}</p>}
              {item?.comparison && goal.controlled && <TimingCheck key={item.comparison.first.join(',')+'-'+item.comparison.second.join(',')} {...item.comparison}/>}
              {!references && item?.evidence && <details className="sf-basis">
                <summary className="cursor-pointer min-h-11 py-3">Supporting excerpts</summary>
                {item.evidence.map((quote,i)=><p key={i}><strong>{i?item.offerTitle:item.requestTitle}</strong> · “{quote}”</p>)}
              </details>}
            </div>
            {supporting}
          </article>
        </div>
      })}
    </div>
    <div className="sf-context">
      {status && <p className={points.length ? 'sf-review-note' : 'sf-empty'} role="status">
        {points.length > 0 && <Clock3 size={15} aria-hidden />}
        {goal.discovery === 'daily_limit' && goal.review && points.length > 0 && !goalOpen
          ? <span title={status}>New entries waiting<span className="sr-only">. {status}</span></span>
          : status}
      </p>}
    </div>
  </div>
}
