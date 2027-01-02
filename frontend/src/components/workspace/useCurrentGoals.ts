import {useEffect,useState} from 'react';
import apiClient from '../../api/client';
import type { Track } from '../../types';
import { hasSynergyField } from './fieldHome';
import type { SynergyStatus } from './Synergy';

// Discovery is governed by the current approved workspace policy. Saving a
// goal note (even one marked Ready) never changes that authority.
export function useCurrentGoals(track:Track|null,workspace:string,viewer?:string) {
  const key=JSON.stringify([workspace,viewer,track?.id]);
  const admitted=!!viewer && !!workspace && hasSynergyField(track?.app??null);
  const [snapshot,show]=useState<{key:string;data:SynergyStatus}>();
  useEffect(()=>{
    if (!admitted || !track?.id)return;
    let pending:AbortController|undefined;
    let poll=0,expiry=0;
    function clear(){
      pending?.abort();clearTimeout(poll);clearTimeout(expiry);show(undefined);
    }
    async function read(){
      if(document.hidden || !navigator.onLine){clear();return;}
      pending?.abort();
      const current=pending=new AbortController();
      const start=performance.now();
      try{
        const {data}=await apiClient.get<SynergyStatus>('/workspaces/'+encodeURIComponent(workspace)+'/features/synergy?edit=true',
          {signal:current.signal,timeout:8000,headers:{'Cache-Control':'no-store'}});
        if(current.signal.aborted)return;
        const left=Math.min(10000-(performance.now()-start),data.expires*1000-Date.now());
        if(!data.owner || data.discovery?.purposeTrack!==track?.id || !(left>0)){clear();return;}
        clearTimeout(expiry);clearTimeout(poll);show({key,data});
        expiry=window.setTimeout(()=>show(undefined),left);
        poll=window.setTimeout(read,Math.max(1000,Math.min(5500,left-2500)));
      }catch{if(!current.signal.aborted)clear();}
    }
    void read();
    document.addEventListener('visibilitychange',read);
    for(const name of ['offline','online','workspace-feature-refresh'])window.addEventListener(name,read);
    return ()=>{
      pending?.abort();clearTimeout(poll);clearTimeout(expiry);
      document.removeEventListener('visibilitychange',read);
      for(const name of ['offline','online','workspace-feature-refresh'])window.removeEventListener(name,read);
    };
  },[admitted,workspace,key,track?.id]);
  return admitted && snapshot?.key===key ? snapshot.data : undefined;
}
