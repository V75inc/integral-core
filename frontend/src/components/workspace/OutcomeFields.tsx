import { useEffect, useRef, useState } from 'react';
import { Plus, X } from 'lucide-react';
import { useScope } from '../../context/ScopeContext';
import {Button} from "../ui"; import { Input, Text } from '../../ui';
import apiClient from '../../api/client';
import type { SynergyStatus } from './Synergy';

type Rule = { id: string; rule: string };
type Props = { value: unknown; onChange?: (next:unknown) => void; labelled?: boolean };
type Field = {id?:string; key: string; type?:string};
export function outcomeField(f:Field) {
  return f.type==='json' && f.id==='synergy-'+f.key && (f.key==='guardrails'||f.key==='synergy_context');
}

function Guardrails({value,onChange,labelled}:Props){
  const rules: Rule[]=Array.isArray(value) ? value : [];
  const next=useRef<string>('');
  const focus=useRef<HTMLButtonElement>(null);
  const inputs=useRef(new Map<string,HTMLInputElement>());
  useEffect(()=>{
    if(!next.current)return;
    (inputs.current.get(next.current)??focus.current)?.focus();
    next.current='';
  },[value]);
  if (!onChange) return <ul className="space-y-1">{rules.map(row=><li key={row.id}>{row.rule}</li>)}</ul>;
  function append(){
    const id=crypto.randomUUID();
    next.current=id;
    onChange?.([...rules,{id,rule:''}]);
  }
  return <fieldset className="min-w-0 space-y-2">
    <legend className={labelled?'sr-only':'text-sm font-medium'}>Guardrails</legend>
    {!rules.length && <Text variant="body-sm" tone="muted">Add at least one guardrail to activate this outcome.</Text>}
    {rules.map((row,i)=><div key={row.id} className="flex min-w-0 items-center gap-1">
      <Input aria-label={'Guardrail '+(i+1)} className="min-w-0 flex-1 text-base" ref={node=>{
        if(node)inputs.current.set(row.id,node);else inputs.current.delete(row.id);
      }} maxLength={180} required value={row.rule} placeholder="What limit must Synergy respect?"
        onChange={e=>onChange(rules.map(item=>item.id===row.id?{...item,rule:e.currentTarget.value}:item))}/>
      <Button type="button" variant="ghost" className="min-h-11 min-w-11" aria-label={'Remove guardrail '+(i+1)} onClick={()=>{
        next.current=rules[i+1]?.id??rules[i-1]?.id??'add';
        onChange(rules.filter(item=>item.id!==row.id));
      }}><X aria-hidden size={16}/></Button>
    </div>)}
    {rules.length<12 && <Button type="button" ref={focus} size="sm" variant="ghost" onClick={append}>
      <Plus aria-hidden size={16}/> Add guardrail
    </Button>}
  </fieldset>;
}

type Source = { id:string; track:string; enabled:boolean };
function Context({value,onChange,labelled}:Props) {
  const {scope}=useScope();
  const id=scope?.workspaceId;
  const ids:string[]=Array.isArray(value)?value:[];
  const [version,refresh]=useState(0);
  const [state,set]=useState<{id:string;sources:Source[]}|null>();
  useEffect(()=>{
    if(!id){set(null);return;}
    const request=new AbortController();
    let timer=0;
    set(undefined);
    apiClient.get<SynergyStatus>('/workspaces/'+encodeURIComponent(id)+'/features/synergy?edit=true',
      {signal:request.signal,timeout:10000,headers:{'Cache-Control':'no-store'}})
      .then(({data})=>{
        if(request.signal.aborted)return;
        const remaining=data.expires*1000-Date.now();
        if(!data.owner || !data.discovery?.sources || !(remaining>0)){set(null);return;}
        const sources=data.discovery.sources.flatMap((src,i)=>src?.id
          ? [{id:src.id,track:src.track,enabled:Boolean([data.policy.needs,data.policy.offers][i])}]:[]);
        set({id,sources});
        timer=window.setTimeout(()=>set(null),Math.min(remaining,2147483647));
      })
      .catch(()=>{if(!request.signal.aborted)set(null);});
    return ()=>{request.abort();clearTimeout(timer);};
  },[id,version]);
  if (state===undefined) return <span role="status">Loading sources…</span>;
  if (!state||state.id!==id) return <div role="status">Context unavailable. <Button type="button" size="sm" variant="ghost" onClick={()=>refresh(v=>v+1)}>Retry</Button></div>;
  const {sources}=state;
  if (!onChange) return <span>{ids.map(k=>sources.find(s=>s.id===k)?.track??'Unavailable source').join(' · ') || 'None selected'}</span>;
  return <fieldset className="min-w-0">
    <legend className={labelled?'sr-only':'text-sm font-medium'}>Context</legend>
    {sources.map(source=><label key={source.id} className="flex items-center gap-2 min-h-11 text-sm">
      <input type="checkbox" className="h-4 w-4 accent-[var(--accent)]" checked={ids.includes(source.id)} disabled={!source.enabled&&!ids.includes(source.id)}
        onChange={e=>onChange(e.target.checked?[...ids,source.id]:ids.filter(v=>v!==source.id))}/>
      {source.track}{!source.enabled?' · Disabled':''}
    </label>)}
    {ids.some(k=>!sources.some(s=>s.id===k))&&<Button type="button" variant="ghost" onClick={()=>onChange(ids.filter(k=>sources.some(s=>s.id===k)))}>Remove unavailable sources</Button>}
    {!ids.length&&<Text variant="body-sm" tone="muted">Select at least one source to activate this outcome.</Text>}
  </fieldset>;
}

export function OutcomeField({name,...props}:Props & {name:string}) {
  return name==='guardrails'?<Guardrails {...props}/>:<Context {...props}/>;
}
