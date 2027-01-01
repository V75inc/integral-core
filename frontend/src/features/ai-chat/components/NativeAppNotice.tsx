import {useEffect, useState, useRef} from "react";
import {FollowThrough, type Progress} from "../../../components/workspace/FollowThrough";
import {useLocation, useNavigate} from "react-router-dom";
import apiClient from "../../../api/client";
import {Text, Surface} from "../../../ui";
import {Button} from "../../../components/ui";

type Notice = {sourceLink?:string;uncertainty?:string;nextDecision?:string;sender:string;reason:string;link:string;linkLabel?:string;workspace?:string;progress?:Progress;resource?:string;available?:number};

async function check(path:string,signal?:AbortSignal) {
  const {data}=await apiClient.get<{notice:Notice|null}>(path,{signal,timeout:4000,headers:{"Cache-Control":"no-store"}});
  return data.notice;
}

export function NativeAppNotice({thread,message}:{thread:string;message:string}) {
  const path="/chat/threads/"+encodeURIComponent(thread)+"/app-notices/"+encodeURIComponent(message);
  const revision=useRef(0);
  const nav=useNavigate();
  const {state}=useLocation();
  const once=useRef<string>();
  const node=useRef<HTMLElement>(null);
  const [live,setLive]=useState<Notice|null>();
  useEffect(()=>{
    if (!live || state?.notice!==message || once.current===message || !node.current) return;
    once.current=message;
    const target=node.current;
    target.focus({preventScroll:true});
    // Each independently authorized message can settle at a different time.
    // Stop anchoring as soon as someone takes control of the conversation.
    const events=['pointerdown','wheel','keydown','touchstart'];
    let frame=0;
    const until=performance.now()+4300;
    function cancel(){
      cancelAnimationFrame(frame);
      for(const key of events)window.removeEventListener(key,cancel,true);
    }
    function settle(){
      if(!target.isConnected || document.activeElement!==target || performance.now()>until)return cancel();
      const box=target.getBoundingClientRect();
      if(box.top<105 || box.bottom>innerHeight-180)target.scrollIntoView({block:'center',behavior:'instant'});
      frame=requestAnimationFrame(settle);
    }
    for(const key of events)window.addEventListener(key,cancel,{capture:true,passive:true});
    target.scrollIntoView({block:'center',behavior:'instant'});
    settle();
    return cancel;
  },[Boolean(live),state,message]);
  useEffect(()=>{
    let serial=0, poll=0, expiry=0;
    let current:AbortController|undefined;
    const clear=()=>{
      revision.current++; serial++; current?.abort(); window.clearTimeout(poll); window.clearTimeout(expiry);
      setLive(undefined);
    };
    async function read(){
      if(document.hidden || !navigator.onLine){clear();return;}
      const token=++serial;
      const generation=revision.current;
      const start=performance.now();
      current=new AbortController();
      const next=await check(path,current.signal).catch(()=>null);
      // A click may have rechecked and lost access while this poll was in flight.
      if(token!==serial || generation!==revision.current)return;
      const remaining=6500-(performance.now()-start);
      if(!next || remaining<=0)revision.current++;
      setLive(remaining>0?next:null);
      window.clearTimeout(expiry);
      if(next && remaining>0){
        expiry=window.setTimeout(()=>{revision.current++;setLive(null);},remaining);
        poll=window.setTimeout(()=>{if(generation===revision.current)void read();},3000);
      }
    }
    function reset(){clear();void read();}
    function refresh(){window.clearTimeout(poll);current?.abort();void read()}
    window.addEventListener('synergy-progress',refresh);
    const events=["online","offline","pageshow","focus","workspace-feature-refresh"];
    for(const key of events)window.addEventListener(key,reset);
    document.addEventListener("visibilitychange",reset);
    window.addEventListener("pagehide",clear);
    void read();
    return ()=>{
      for(const key of events)window.removeEventListener(key,reset);
      document.removeEventListener("visibilitychange",reset);
      window.removeEventListener("pagehide",clear);
      clear();
    };
  },[path]);
  if(!live)return <Text variant="body-sm" tone="muted">{live===null?"App notice unavailable":"Checking access…"}</Text>;
  const open=async (kind:'sourceLink'|'link')=>{
    const clicked=revision.current;
    const next=await check(path).catch(()=>null);
    if(document.hidden || clicked!==revision.current)return;
    const dest=next?.[kind];
    if(dest && dest===live[kind] && /^\/tracks\/[^/?#]+\?entry=/.test(dest))nav(dest);
    else {revision.current++;setLive(null);}
  };
  return <section ref={node} tabIndex={-1} aria-label="App notice">
    <Surface tone="panel-2" padding="md" radius="card" className="space-y-2">
      <Text as="p" variant="heading-sm">{live.sender} · AI agent</Text>
      <Text as="p" variant="body-sm">{live.reason}</Text>
      {live.uncertainty && <Text as="p" variant="body-sm" tone="muted">Still uncertain · {live.uncertainty}</Text>}
      {live.nextDecision && <Text as="p" variant="body-sm">Next decision · {live.nextDecision}</Text>}
      {live.workspace && live.progress && live.resource && live.available && <FollowThrough key={live.progress.reference} workspace={live.workspace} progress={live.progress} resource={live.resource} available={live.available}/>}
      <div className="flex flex-wrap gap-2">
        {live.sourceLink && <Button variant="outline" onClick={()=>void open('sourceLink')}>Review source</Button>}
        <Button variant="outline" onClick={()=>void open('link')}>{live.linkLabel ?? 'Review offer'}</Button>
      </div>
    </Surface>
  </section>;
}
