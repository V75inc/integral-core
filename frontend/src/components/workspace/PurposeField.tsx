import { Fragment, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, Briefcase, Compass, FileText, GraduationCap, HeartHandshake, Laptop, List, MapPin, MessageCircle, Network, ScanBarcode, Presentation, Target, Users, Wifi } from 'lucide-react';
import { discoveryStatus, ReviewActions, type Goal, type Gap, type Suggestion } from './Synergy';
import { FollowThrough } from './FollowThrough';
import type { Focus } from './SynergyField';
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
  return 'Suggested';
};

export function orderedNeeds(items:Suggestion[],gaps:Gap[]) {
  return [...items,...gaps].sort((a,b)=>a.request.localeCompare(b.request));
}

function position(i:number,count:number) {
  // Leave the whole caption below each endpoint clear of the connecting line.
  if(count<=2) return [count===1?50:(i?75:25),55];
  const a=(i/count)*Math.PI*2-Math.PI/2;
  return [50+Math.cos(a)*36,47+Math.sin(a)*35];
}

export function PurposeField({id,compact,goal,gaps,items,focus,list,setList,select,onExit,filter,filtered}: {
  id:string;compact:boolean;goal:Goal;gaps:Gap[];items:Suggestion[];focus?:Focus;list:boolean;setList:(v:boolean)=>void;
  select:(next:Focus)=>void;onExit:(index:number,target:string)=>void;
  filter?:(point:Point)=>void;filtered?:boolean;
}) {
  const labels=goal.labels;
  const tracks=goal.scope?.tracks;
  const context=tracks ? tracks+' approved '+(tracks===1?'Track':'Tracks') : goal.scope?.excerpts ? goal.scope.excerpts+' approved excerpts' : '';
  const mission=Boolean(goal.intent && !goal.target);
  const warning=goal.discovery && ['stale','daily_limit','budget','unavailable','pending'].includes(goal.discovery);
  const measured=labels?.unit !== null;
  const SourceIcon=measured ? HeartHandshake : FileText;
  const singular=goal.discovery?'connection':labels?.left.toLowerCase() ?? 'need';
  const points:Point[]=orderedNeeds(items,gaps);
  const readingGoal = compact && focus?.part === 'match' && focus.pair === goal.path;
  const selected=points.find(p=>identity(p)===focus?.pair);
  const graph=useRef<HTMLDivElement>(null);
  const [inspection,inspect]=useState<string>();
  const [width,setWidth]=useState(0);
  useEffect(()=>{
    const el=graph.current;
    if(!el)return;
    const observer=new ResizeObserver(()=>setWidth(el.clientWidth));
    observer.observe(el);setWidth(el.clientWidth);return ()=>observer.disconnect();
  },[]);
  const rows=points.length>6 || (width<385 && points.length>4);
  const sparse=points.length<=2;
  const height=sparse ? (width>=740 ? 304 : 252) : rows ? 100*Math.ceil(points.length/2)+113 : Math.min(510,Math.max(322,width*.6));
  const at=(i:number)=>rows?[i%2?75:25,(94+100*Math.floor(i/2))*100/height]:position(i,points.length);
  const origin=rows?[50,29*100/height]:[50,sparse?20:47];
  // Two separate targets share one caption in Hybrid. A source selection
  // explicitly moves the Feed to the corresponding request or offer.
  // In compact Hybrid even a narrow pane can show both endpoints of a
  // sparse pair. Keep them separate as the reader moves between posts.
  const spread = width>=740 ? 46 : width>=440 && !rows ? 32 : compact && sparse && width>=300 ? 28 : 0;
  const summary=items.filter(p=>stage(p)==='Suggested').length;
  const active=items.filter(p=>stage(p)==='Coordinating').length;
  const reports=items.filter(p=>stage(p)==='Reported').length;
  const clear=()=>{inspect(undefined);select({pair:'',part:'match'})};
  const choose=(point:Point,fromList=false,part:'request'|'offer'='request')=>{
    select({pair:identity(point),part});
    if(!fromList && graph.current && width<440 && !compact) {
      requestAnimationFrame(()=>graph.current?.querySelector('.sf-selected')?.scrollIntoView({block:'nearest',behavior:'instant'}));
    }
    if(fromList){
      setList(false);
      requestAnimationFrame(()=>graph.current?.querySelector<HTMLButtonElement>('[aria-pressed=true]')?.focus());
    }
  };
  return <div className="sf-ecosystem" ref={graph} onKeyDown={e=>{
    if(e.key==='Escape' && !list && !e.defaultPrevented){
      clear();graph.current?.querySelector<HTMLButtonElement>('.sf-hub')?.focus();
    }
  }}>
    {(!goal.discovery || points.length>0) && <div className="sf-tools">
      <span>{points.length} {points.length===1?singular:(labels?.pluralLeft ?? 'needs')} { !goal.discovery && <>· {gaps.length} open</>}</span>
      <div className="sf-switch" role="group" aria-label="Field view">
        <button aria-pressed={!list} onClick={()=>setList(false)}><Network size={16} aria-hidden/>Map</button>
        <button aria-pressed={list} onClick={()=>setList(true)}><List size={16} aria-hidden/>List</button>
      </div>
    </div>}
    {mission ? <div role="heading" aria-level={2} className="sf-objective">{goal.title}</div> :
      <Link className="sf-objective" aria-current={readingGoal || undefined} data-exit="goal" to={goal.path} onClick={()=>onExit(0,'goal')}>{goal.title}<ArrowUpRight size={15} aria-hidden/></Link>}
    {context && <div className="sf-copy sf-mission">
      {goal.target && <p><strong>Target</strong> · {goal.target}</p>}
      <details className="sf-basis">
        <summary className="cursor-pointer min-h-11 py-3">{context} · How discovery works</summary>
        {!mission && <p><strong>Purpose</strong> · {goal.intent}</p>}
        {goal.focus && <p><strong>Look for</strong> · {goal.focus}</p>}
        <p>{tracks ? 'New and edited entries can bring earlier evidence back into view.' : 'Only the approved excerpts are reviewed.'} Suggestions leave the decision with you.</p>
        {tracks && <p>To revisit an earlier insight, ask the workspace assistant what Synergy has found about your topic.</p>}
      </details>
    </div>}
    {goal.discovery && (!points.length || warning) && <p role="status" className="sf-empty">{discoveryStatus(goal.discovery)}</p>}
    {!list && points.length>0 && <div className="sf-map sf-constellation" data-rows={rows} data-sparse={sparse} role="group" aria-label="Goal and related entries" style={{height}}>
      <svg className="sf-edges" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden>
        {points.map((p,i)=>{
          const [x,y]=at(i);
          return <path key={identity(p)} data-active={p===selected} data-open={!('offer' in p)} d={rows?
            'M50 '+origin[1]+' V'+(y-7)+' Q50 '+y+' '+(x===75?56:44)+' '+y+' H'+x:
            sparse ? 'M50 '+origin[1]+' Q50 39 '+x+' '+y:
            'M50 47 Q'+((x+50)/2+(47-y)*.19)+' '+((y+47)/2+(x-50)*.19)+' '+x+' '+y}/>;
        })}
      </svg>
      <button className="sf-hub" aria-current={readingGoal || undefined} style={{left:origin[0]+'%',top:origin[1]+'%'}} aria-label="Show goal overview" onClick={clear}><Target aria-hidden size={25}/></button>
      {points.map((p,i)=>{
        const [x,y]=at(i);const Glyph=symbols.get(p.marker ?? '') ?? (measured?Users:FileText);
        const offset='offer' in p ? spread : 0;
        const offerActive=Boolean(offset && selected===p && focus?.part==='offer');
        return <Fragment key={identity(p)}>
          {offset>0 && <span aria-hidden className="sf-potential" data-on={p===selected}
            style={{left:x+'%',top:y+'%',width:2*offset}}/>}
          <button className="sf-branch" type="button"
            style={{left:`calc(${x}% - ${offset}px)`,top:y+'%'}} aria-pressed={p===selected && !offerActive} data-stage={stage(p)}
            aria-label={p.resource+' · '+stage(p)+' · '+p.requestTitle} onClick={()=>choose(p)}>
            <span className="sf-glyph"><Glyph size={20} aria-hidden/></span>
            <span className="sf-caption" style={{marginLeft:2*offset}}><strong>{p.resource}</strong>
              <small>{stage(p)}</small></span>
          </button>
          {offset>0 && 'offer' in p && <button type="button" className="sf-branch sf-supply"
            style={{left:`calc(${x}% + ${offset}px)`,top:y+'%'}} aria-pressed={offerActive}
            aria-label={sourceCaption(p)+' · '+p.resource}
            title={sourceCaption(p)} onClick={()=>choose(p,false,'offer')}>
            <span className="sf-glyph"><SourceIcon size={19} aria-hidden/></span>
          </button>}
        </Fragment>;
      })}
    </div>}
    {!list && points.length>0 && !selected && <div className="sf-copy sf-overview">
      <h2><Compass size={18} aria-hidden/>{mission?'Explore connections':'Explore this goal'}</h2>
      <p>{measured ? [summary+' suggested',active+' coordinating',reports+' reported'].join(' · ') : summary+' suggested'}</p>
      {gaps.length>0 && <p>Still looking for {gaps.map(g=>g.resource.toLowerCase()).join(' and ')}. Select an open item to review its source.</p>}
      {!gaps.length && <p>Select a point to see its sources and next step.</p>}
    </div>}
    <div className={list?'sf-list':'sf-selected'}>
      {(list?points:selected?[selected]:[]).map(p=>{
        const index=points.indexOf(p);
        const item='offer' in p?p:null;
        const exit=(target:string)=>onExit(index,target);
        const target=item?.progress?.target??p.requested;
        const checking=inspection===identity(p);
        return <div key={identity(p)}>
          {list && <button className="sf-locate" onClick={()=>choose(p,true)}><MapPin size={16} aria-hidden/>Show on map</button>}
          <article className="sf-detail">
            <div className="sf-copy">
              <h2>{p.requestTitle}</h2>
              <p>{!measured ? (item?.why ?? 'No related entry yet. Check the original source.') : item ? item.offerTitle+' · '+item.available+' offered for '+target+' needed. '+(item.progress?.advice??labels?.question ?? 'Confirm availability and timing with the contributor.') :
                'Seeking '+target+' · '+p.resource+'. Check the original request or discuss an alternative with the team.'}</p>
              {item?.uncertainty && <p><strong>Still uncertain</strong> · {item.uncertainty}</p>}
              {item?.nextDecision && <p><strong>Next decision</strong> · {item.nextDecision}</p>}
              {item?.evidence && <details className="sf-basis">
                <summary className="cursor-pointer min-h-11 py-3">Supporting excerpts</summary>
                {item.evidence.map((quote,i)=><p key={i}><strong>{i?item.offerTitle:item.requestTitle}</strong> · “{quote}”</p>)}
              </details>}
            </div>
            <div className="sf-sources">
              <Link data-exit="request" className={!list && focus?.part==='request'?'sf-chosen':undefined} to={p.request} onClick={()=>exit('request')}>{labels?.left ?? 'Request'} <ArrowUpRight size={14} aria-hidden/></Link>
              {item && <Link data-exit="offer" className={!list && focus?.part==='offer'?'sf-chosen':undefined} to={item.offer} onClick={()=>exit('offer')}>{labels?.right ?? 'Offer'} <ArrowUpRight size={14} aria-hidden/></Link>}
              {item?.conversation && <Link className="sf-chat" data-exit="chat" state={{notice:item.message}} to={'/agent?thread='+encodeURIComponent(item.conversation)} onClick={()=>exit('chat')}><MessageCircle size={16} aria-hidden/>Open in Chat</Link>}
            </div>
            <div className="sf-decide">
              {item?.progress && <button aria-expanded={checking} onClick={e=>{
                const panel=e.currentTarget.closest('article');
                inspect(checking?undefined:identity(p));
                if(!checking) requestAnimationFrame(()=>panel?.querySelector('.sf-follow')?.scrollIntoView({block:'nearest'}));
              }}>{checking?'Close follow-up':'Follow up'}</button>}
              {filter && <button aria-pressed={!!filtered} onClick={()=>filter(p)}>{filtered?'All entries':'Focus feed'}</button>}
              {!list && <button onClick={clear}>Overview</button>}
            </div>
            {item?.progress && item.available !== null && checking && <>
              <FollowThrough key={item.progress.reference} workspace={id} progress={item.progress} resource={p.resource} available={item.available}/>
              <ReviewActions id={id} item={item}/>
            </>}
            {item && !item.progress && <ReviewActions id={id} item={item}/>}
          </article>
        </div>
      })}
    </div>
  </div>
}
