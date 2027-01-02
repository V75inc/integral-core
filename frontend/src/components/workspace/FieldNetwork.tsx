import { SynergyIcon } from '../../lib/synergyIdentity';
import { Fragment, useId, useEffect, useState } from 'react';
import { FileText } from 'lucide-react';
import type { Suggestion } from './Synergy';
import type { Focus } from './SynergyField';
import { fieldGraph, fieldLayout } from './fieldGraph';
import { pairKey } from './fieldHome';

type Props = {
  labels:string[];
  items:Suggestion[];
  states?:string[]; width:number;compact?:boolean;
  active?:Suggestion;
  current?:number;
  lens?:number;
  focus?:Focus;
  detail?:Suggestion;
  detailId:string;
  goalOpen:boolean;
  goalId:string;
  awaiting:boolean;
  overview:()=>void;
  zoom:(index:number)=>void;
  choose:(item:Suggestion,part:Focus['part'])=>void;
};

export function FieldNetwork({states,compact,labels,items,width,active,current,lens,focus,detail,detailId,
  goalOpen,goalId,awaiting,overview,zoom,choose}:Props) {
  const info=useId();
  const network=fieldGraph(labels,items,lens);
  const {goals,records}=network;
  const [viewport,setViewport]=useState(()=>window.innerHeight);
  useEffect(()=>{
    if(!compact)return;
    const resize=()=>setViewport(window.innerHeight);
    window.addEventListener('resize',resize);
    return ()=>window.removeEventListener('resize',resize);
  },[compact]);
  const {position,height}=fieldLayout(network,Math.max(240,width),compact ? Math.max(240,viewport-508) : undefined);
  type Node = Parameters<typeof position>[0];
  const at=(node:Node)=>{
    const {x,y}=position(node);
    return {left:x+'%',top:y,'--sf-room':(2*Math.min(x,100-x))+'cqi'};
  };
  const path=(a:Node,b:Node)=>{
    const start=position(a),end=position(b);
    const dx=end.x-start.x,dy=end.y-start.y;
    const curve=Math.min(18,Math.abs(dy)*.18);
    return `M${start.x} ${start.y} Q${(start.x+end.x)/2} ${(start.y+end.y)/2+Math.sign(dx)*curve} ${end.x} ${end.y}`;
  };
  const link=(from:Node,to:Node,kind:'group'|'insight'|'citation',on:boolean,index:number)=>{
    const d=path(from,to);
    return <>
      <path d={d} data-kind={kind} data-active={on}/>
      <path d={d} className="sf-path-hit" onClick={e=>{
        const node=e.currentTarget.closest('.sf-network')?.querySelectorAll<HTMLButtonElement>('[data-vertex]')[index];
        node?.focus({preventScroll:true});
        node?.click();
      }}/>
    </>;
  };
  const nodes=goals.flatMap(g=>g.insights);
  const hasCenter=goals.length>1;
  const heading=hasCenter ? 'Outcomes and suggested connections' : 'Outcome and suggested connections';
  return <div className="sf-map sf-constellation sf-network" data-single="true" style={{height}}
    role="group" aria-label={heading} aria-describedby={info}>
    <span className="sr-only" id={info}>
      {hasCenter && 'The centre groups your outcomes in this Field. '}Dotted lines lead from each suggested connection to its sources.
    </span>
    <svg className="sf-edges" viewBox={`0 0 100 ${height}`} preserveAspectRatio="none" aria-hidden>
      {hasCenter && goals.map((g,i)=><Fragment key={g.index}>
        {link('field',g,'group',g.index===current,i)}
      </Fragment>)}
      {goals.map(g=>g.insights.map(item=><Fragment key={pairKey(item)}>
        {link(g,item,'insight',item===active,goals.length+nodes.indexOf(item))}
      </Fragment>))}
      {records.map(record=>record.citations.map(({item})=><Fragment key={pairKey(item)+record.path}>
        {link(item,record,'citation',item===active,goals.length+nodes.indexOf(item))}
      </Fragment>))}
    </svg>
    {hasCenter && <button type="button" className="sf-origin" style={at('field')} aria-label="View all outcome details"
      title="All outcomes in this Field" onClick={overview} aria-expanded={goalOpen} aria-controls={goalId}>
      <SynergyIcon size={23} aria-hidden/>
    </button>}
    {goals.map(g=>{
      const name=(hasCenter ? 'Focus on outcome ' : lens!==undefined ? 'All outcomes · Return from outcome ' : 'Outcome details · Outcome ')+(g.index+1)+' · '+g.label;
      const status=!g.insights.length ? ((states ? ['waiting','pending','daily_limit'].includes(states[g.index]) : awaiting)?'Awaiting review':'No suggestion yet') : '';
      return <button type="button" key={g.index} className="sf-hub" data-vertex="goal" style={at(g)}
        title={name} aria-label={status ? name+' · '+status : name} aria-pressed={current===g.index}
        onClick={()=>hasCenter ? zoom(g.index) : overview()}>
        {labels.length>1 ? <span aria-hidden>{g.index+1}</span> : <SynergyIcon size={22} aria-hidden/>}
        {status && <span className="sr-only">{status}</span>}
      </button>;
    })}
    {nodes.map(item=><button type="button" key={pairKey(item)} data-vertex="insight"
      className="sf-star" style={at(item)} aria-label={'Inspect connection: '+item.resource}
      title={item.resource} aria-controls={detailId} aria-expanded={item===detail}
      aria-pressed={item===active} onClick={()=>choose(item,'match')}>
      <SynergyIcon size={18} aria-hidden/>
    </button>)}
    {records.map(record=>{
      const ref=record.citations.find(c=>c.item===active)??record.citations[0];
      const {item,part}=ref;
      const title=(part==='request'?item.requestTitle:item.offerTitle) || 'Source';
      const count=record.citations.length;
      return <button type="button" key={record.path} className="sf-branch" data-vertex="source"
        style={at(record)} data-linked={item===active} data-shared={count>1} aria-label={title+' · '+(count===1?item.resource:count+' connections')}
        title={title} aria-controls={detailId} aria-expanded={item===detail}
        aria-pressed={focus?.pair===pairKey(item) && focus.part===part}
        onClick={()=>choose(item,part)}>
        <span className="sf-glyph"><FileText size={17} aria-hidden/></span>
      </button>;
    })}
  </div>;
}
