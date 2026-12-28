import {useEffect, useState, useRef} from "react";
import {useNavigate} from "react-router-dom";
import apiClient from "../../../api/client";
import {Text, Surface} from "../../../ui";
import {Button} from "../../../components/ui";

type Notice = {sender:string;reason:string;link:string};

async function check(path:string,signal?:AbortSignal) {
  const {data}=await apiClient.get<{notice:Notice|null}>(path,{signal,timeout:4000,headers:{"Cache-Control":"no-store"}});
  return data.notice;
}

export function NativeAppNotice({thread,message}:{thread:string;message:string}) {
  const path="/chat/threads/"+encodeURIComponent(thread)+"/app-notices/"+encodeURIComponent(message);
  const revision=useRef(0);
  const nav=useNavigate();
  const [live,setLive]=useState<Notice|null>();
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
      const start=performance.now();
      current=new AbortController();
      const next=await check(path,current.signal).catch(()=>null);
      if(token!==serial)return;
      const remaining=6500-(performance.now()-start);
      if(!next || remaining<=0)revision.current++;
      setLive(remaining>0?next:null);
      window.clearTimeout(expiry);
      if(next && remaining>0){
        expiry=window.setTimeout(()=>{revision.current++;setLive(null);},remaining);
        poll=window.setTimeout(read,3000);
      }
    }
    function reset(){clear();void read();}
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
  return <section aria-label="App notice">
    <Surface tone="panel-2" padding="md" radius="card" className="space-y-2">
      <Text as="p" variant="heading-sm">{live.sender} · AI agent</Text>
      <Text as="p" variant="body-sm">{live.reason}</Text>
      <Button variant="outline" onClick={async()=>{
        const clicked=revision.current;
        const next=await check(path).catch(()=>null);
        if(document.hidden || clicked!==revision.current)return;
        if(next && next.link===live.link && /^\/tracks\/[^/?#]+\?entry=/.test(next.link))nav(next.link);
        else setLive(null);
      }}>Review offer</Button>
    </Surface>
  </section>;
}
