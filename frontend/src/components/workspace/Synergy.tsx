import { useEffect, useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { ArrowLeft, ArrowUpRight, MessageCircle, Network, ShieldCheck } from 'lucide-react';
import apiClient from '../../api/client';
import { Surface, Text } from '../../ui';
import { Button, Modal } from '../ui';
import { AppSelect } from '../ui/AppSelect';

const endpoint = (id: string) => '/workspaces/' + encodeURIComponent(id) + '/features/synergy';
export function useSynergySettingsAvailable(id: string, open: boolean) {
  const [admittedId, setAdmittedId] = useState<string>();
  useEffect(() => {
    setAdmittedId(undefined);
    if (!open || !id) return;
    const controller = new AbortController();
    apiClient.get<Status>(endpoint(id) + '?edit=true', {signal: controller.signal})
      .then(() => { if (!controller.signal.aborted) setAdmittedId(id); })
      .catch(() => { if (!controller.signal.aborted) setAdmittedId(undefined); });
    return () => controller.abort();
  }, [id, open]);
  return open && admittedId === id;
}
type Policy = {
  enabled: boolean; purpose: string; identity: string; needs: boolean; offers: boolean;
  suggest: boolean; spare: number; inbox: boolean; chat: boolean; first: string;
  operation: string; execute: boolean; dry_run: boolean; external: boolean;
};
type Status = {
  version: string; policy: Policy; owner: boolean; running: boolean; expires: number;
  vocabularyModel?: string; operations?: string[]; reviewer: string; actionsAllowed?: boolean; inboxAllowed?: boolean; chatOffer?: {title:string;consent:string}|null; status: null | { last: number; sweeps: number; route: string };
};
type Suggestion = {
  purpose: string; reference?: string;
  request: string; offer: string; why: string; resource:string; requested: number; available: number; action: string; conversation?: string;
};
type Field = {enabled: boolean; proposal?: null | Suggestion; others?: Suggestion[]};

function Hint({children}: {children: ReactNode}) {
  return <Text as="p" variant="body-sm" tone="muted">{children}</Text>;
}

function Toggle({checked, onChange, children, disabled=false}: {
  checked:boolean; onChange?:(value:boolean)=>void; children:ReactNode; disabled?:boolean;
}) {
  return <label className="flex min-h-11 items-center gap-3">
    <input className="size-4 shrink-0 accent-[var(--brand-accent)]" type="checkbox" checked={checked} disabled={disabled || !onChange}
      onChange={e=>onChange?.(e.target.checked)} />
    <Text variant="body-sm">{children}</Text>
  </label>;
}

export function SynergySettings({id, close, back}: {id:string; close:()=>void; back:()=>void}) {
  const [snapshot,setSnapshot]=useState<Status>();
  const [draft,setDraft]=useState<Policy>();
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [saved,setSaved]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    apiClient.get<Status>(endpoint(id)+'?edit=true',{signal:controller.signal})
      .then(({data})=>{if(!controller.signal.aborted){setSnapshot(data);setDraft(data.policy);}})
      .catch(()=>{if(!controller.signal.aborted)setError('Workspace configuration unavailable. Check your access or reopen settings.');});
    return ()=>controller.abort();
  },[id]);
  const edit=(patch:Partial<Policy>)=>{
    if(draft)setDraft({...draft,...patch}); setSaved(''); setError('');
  };
  async function save() {
    if(!snapshot||!draft||busy)return;
    setError('');setBusy(true);
    try {
      const {data}=await apiClient.put<Status>(endpoint(id),{version:snapshot.version,policy:draft,...(draft.chat?{consent:snapshot.chatOffer?.consent}:{})});
      setSnapshot(data);setDraft(data.policy);
      setSaved(data.running?'Saved. Observation enabled.':data.policy.enabled?'Saved. Observation is paused.':'Saved. Observation is off.');
      window.dispatchEvent(new Event('workspace-feature-refresh'));
    } catch {setError('Could not confirm these settings. Reopen Synergy to check the current permissions and version.');}
    finally{setBusy(false);}
  }
  const workshop = draft?.purpose === 'workshop.v1';
  const equipment = draft?.purpose === 'operations.v1';
  const missing=draft?.enabled && !(draft.needs && draft.offers && draft.suggest);
  return <Modal open onClose={close} title="Synergy" titleIcon={<Network size={17}/>}>
    <Modal.Body>
      <div><Button size="sm" variant="ghost" icon={<ArrowLeft size={14}/>} onClick={back}>Workspace settings</Button></div>
      {!snapshot && !error && <div role="status">Loading settings…</div>}
      {draft && snapshot && <>
        <Surface tone="panel-2" radius="card" padding="md" className="space-y-1">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <Text variant="heading-sm">{workshop ? 'Connect workshops with volunteer skills' : equipment ? 'Match equipment requests to loans' : 'Connect resource needs and offers'}</Text>
            <Text variant="label" tone="muted">
              {snapshot.running?(snapshot.status?'Enabled':'Awaiting first check'):snapshot.policy.enabled?'Paused':'Off'}
            </Text>
          </div>
          {snapshot.vocabularyModel
            ? <Hint>DeepSeek V4.1 Flash on Ollama Cloud compares approved public terms only. Private records stay here. Suggestions require your review.</Hint>
            : <Hint>Check new records every minute. Suggestions stay in this workspace. A private hold needs your approval.</Hint>}
          <Toggle checked={draft.enabled} disabled={!snapshot.owner && !snapshot.policy.enabled}
            onChange={enabled=>edit({enabled,...(!enabled?{execute:false,dry_run:true,inbox:false,chat:false}:{})})}>Enable Synergy</Toggle>
          {snapshot.status && <Hint>Last completed check · {new Date(snapshot.status.last*1000).toLocaleTimeString()} · {snapshot.status.sweeps} {snapshot.status.sweeps===1?'sweep':'sweeps'}</Hint>}
          {!snapshot.owner && <Hint>The workspace owner must authorize this source pair. An admin can stop it.</Hint>}
        </Surface>
        <section>
          <Text variant="heading-sm">Purpose and access</Text>
          <Hint>{snapshot.reviewer} · Choose which Tracks this profile may read. Review expires {new Date(snapshot.expires*1000).toLocaleTimeString()}.</Hint>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4">
            <Toggle checked={draft.needs} onChange={needs=>edit({needs})}>Read requests</Toggle>
            <Toggle checked={draft.offers} onChange={offers=>edit({offers})}>{equipment ? 'Read loans' : 'Read offers'}</Toggle>
          </div>
          <Toggle checked={draft.suggest} onChange={suggest=>edit({suggest})}>Show permitted suggestions in the Field</Toggle>
          <AppSelect variant="field" aria-label="Match threshold" value={String(draft.spare)} onValueChange={v=>edit({spare:Number(v)})}
            options={[{value:'0',label:'Cover the requested quantity'},{value:'1',label:'Keep at least one spare'},{value:'2',label:'Keep at least two spare'}]}/>
        </section>
        <section>
          <Text variant="heading-sm">Insight channels</Text>
          <Hint>One alert per opportunity. The first enabled channel with permission takes priority.</Hint>
          {snapshot.chatOffer ? <>
            <Toggle checked={draft.chat} disabled={!draft.enabled} onChange={chat=>edit({chat})}>Chat · {snapshot.chatOffer.title}</Toggle>
            <Hint>I agree to receive notices here. The fact a notice arrived stays in my chat history even after evidence expires.</Hint>
          </> : <Toggle checked={false}>Chat · Verified sender required</Toggle>}
          <Toggle checked={draft.inbox} disabled={snapshot.inboxAllowed === false} onChange={inbox=>edit({inbox})}>Notify me in Inbox</Toggle>
          <Hint>Inbox keeps a neutral notice even if access changes. Evidence is checked again when opened.</Hint>
          <AppSelect variant="field" aria-label="Preferred order" value={draft.first} onValueChange={first=>edit({first})}
            options={[{value:'chat',label:'Chat first, then Inbox'},{value:'inbox',label:'Inbox first, then Chat'}]}/>
        </section>
        {snapshot.actionsAllowed !== false && <section className="space-y-1">
          <Text variant="heading-sm">Actions</Text>
          <Hint>Grant one scoped operation separately. External delivery is unavailable.</Hint>
          <AppSelect variant="field" aria-label="Operation" value={draft.operation} onValueChange={operation=>edit({operation,execute:false,dry_run:true})}
            options={[{value:'none',label:'Suggest only'},{value:'flag',label:'Flag for private review'},{value:'reserve',label:'Request a reservation review'}].filter(o=>o.value==='none'||snapshot.operations?.includes(o.value))}/>
          {draft.operation!=='none' && <>
            <Toggle checked={draft.execute} onChange={execute=>edit({execute,dry_run:true})}>Allow this operation</Toggle>
            <Toggle checked={draft.dry_run} disabled={!draft.execute} onChange={dry_run=>edit({dry_run})}>Dry run only</Toggle>
            <Hint>{draft.operation==='flag'?'Turning this off or changing the rule clears the active review flag.':'Only an owner can hold the entire offer in this workspace. No booking or message is sent.'}</Hint>
          </>}
          <div className="flex items-center gap-2"><ShieldCheck size={16}/><Hint>Private workspace only · No external writes</Hint></div>
        </section>}
      </>}
      {error && <div role="alert"><Text tone="danger">{error}</Text></div>}
    </Modal.Body>
    <Modal.Footer>
      <div className="flex items-center flex-wrap justify-between gap-3 w-full">
        <span role="status"><Text variant="body-sm">{missing?'Select both sources and allow suggestions.':saved}</Text></span>
        <Button variant="primary" loading={busy} disabled={!draft||!!missing||busy||(!snapshot?.owner&&draft.enabled)} onClick={save}>Save Synergy</Button>
      </div>
    </Modal.Footer>
  </Modal>;
}

const outcomes:Record<string,string>={held:'Offer held privately',released:'Hold released',declined:'Request declined',dismissed:'Review dismissed',flag:'Flagged for private review',approval_required:'Human approval required · No reservation made',denied:'Action withheld · No grant',preview:'Dry run · No action taken'};

function ReviewActions({id,item}:{id:string;item:Suggestion}) {
  const [pending,setPending] = useState(false);
  const [error,setError] = useState('');
  async function decide(decision:string) {
    if(!item.reference || pending)return;
    setPending(true);
    setError('');
    try {
      await apiClient.put(endpoint(id), {decision,reference:item.reference});
      window.dispatchEvent(new Event('workspace-feature-refresh'));
    } catch {
      setError('Could not confirm this change. Check the latest offer before retrying.');
    } finally {
      setPending(false);
    }
  }
  if(!outcomes[item.action])return null;
  return <div className="space-y-1">
    <div role="status"><Text variant="label" weight="medium">{outcomes[item.action]}</Text></div>
    {item.reference && <>
      {item.action==='approval_required' && <Hint>A private hold sets aside this whole offer for one request until release, expiry or a change in scope or evidence. No external booking.</Hint>}
      <div className="flex items-center flex-wrap gap-2">
        {item.action==='approval_required' && <>
          <Button variant="outline" disabled={pending} onClick={()=>decide('hold')}>Hold offer</Button>
          <Button variant="ghost" disabled={pending} onClick={()=>decide('decline')}>Decline</Button>
        </>}
        {item.action==='held' && <Button variant="outline" disabled={pending} onClick={()=>decide('release')}>Release hold</Button>}
        {item.action==='flag' && <Button variant="ghost" disabled={pending} onClick={()=>decide('dismiss')}>Dismiss flag</Button>}
      </div>
    </>}
    {error && <div role="alert"><Text tone="danger">{error}</Text></div>}
  </div>;
}

export function SynergyField({id}:{id:string}) {
  const [data,setData]=useState<Field>();
  const [issue,setIssue]=useState<string>();
  const [seen,setSeen]=useState(false);
  useEffect(()=>{
    let run=0, expiry=0, poll=0, failures=0;
    let current:AbortController|undefined;
    const clear=()=>{run++;current?.abort();window.clearTimeout(expiry);window.clearTimeout(poll);setData(undefined);};
    const read=async()=>{
      if(document.hidden || !navigator.onLine){clear();return;}
      const serial=++run;
      current?.abort();current=new AbortController();
      const started=performance.now();
      try{
        const r=await apiClient.get<Field>(endpoint(id),{signal:current.signal,timeout:5000,headers:{'Cache-Control':'no-store'}});
        if(serial!==run)return;
        const remaining=10000-(performance.now()-started);
        if(remaining<=0)throw Error('stale');
        failures=0;
        setData(r.data);setIssue(undefined);setSeen(r.data.enabled);
        window.clearTimeout(expiry);
        if(r.data.enabled){
          expiry=window.setTimeout(()=>setData(undefined),remaining);
          poll=window.setTimeout(read,4000);
        }
      }catch(e){
        if(serial!==run)return;
        // Clear the suggestion and recipient-only path immediately, even during recovery.
        clear();
        const status=(e as {response?:{status?:number}}).response?.status;
        if(status===401 || status===403 || status===404){
          setIssue(undefined);
          setSeen(false);
          return;
        }
        if((status===undefined || status>=500) && failures<3){
          setIssue('Synergy is temporarily unavailable. Retrying…');
          poll=window.setTimeout(read,2000*2**failures);
          failures++;
        }else{
          setIssue('Synergy is unavailable. Reopen this workspace to retry.');
        }
      }
    };
    const reset=()=>{clear();failures=0;void read();};
    const signals=['workspace-feature-refresh','focus','offline','online','pageshow'];
    for(const s of signals)window.addEventListener(s,reset);
    document.addEventListener('visibilitychange',reset);
    window.addEventListener('pagehide',clear);
    void read();
    return ()=>{clear();for(const s of signals)window.removeEventListener(s,reset);document.removeEventListener('visibilitychange',reset);window.removeEventListener('pagehide',clear);};
  },[id]);
  if(issue && seen)return <div role="status"><Hint>{issue}</Hint></div>;
  if(!data?.enabled)return null;
  const items=data.proposal ? [data.proposal,...(data.others??[])] : [];
  return <section aria-label="Synergy Field" className="space-y-3">
    <div className="flex items-center gap-2"><Network size={19}/><Text variant="heading-md">Synergy</Text><Text variant="meta" tone="muted">Field</Text></div>
    {!items.length ? <Hint>No suggested connections to show.</Hint> : items.map(item=>(
      <Surface key={item.request+item.offer} tone="panel-2" radius="card" padding="md" className="space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-3">
          <Link className="inline-flex min-w-0 [overflow-wrap:anywhere] gap-2 items-center min-h-11" to={item.request}><Text variant="body" weight="medium">Request · {item.purpose==='workshop.v1' ? `${item.resource} · ${item.requested} h` : `${item.requested} ${item.resource}${item.requested===1||item.purpose!=='operations.v1'?'':'s'}`}</Text><ArrowUpRight size={14}/></Link>
          <div className="flex flex-1 items-center gap-2 justify-center max-sm:max-w-40">
            <span className="flex-1 border-t border-dashed border-current min-w-5" aria-hidden="true"/>
            <Text variant="meta" tone="muted">Suggested</Text>
            <span className="flex-1 border-t border-dashed border-current min-w-5" aria-hidden="true"/>
          </div>
          <Link className="inline-flex min-w-0 [overflow-wrap:anywhere] gap-2 items-center min-h-11" to={item.offer}><Text variant="body" weight="medium">{item.purpose==='operations.v1'?'Loan':'Offer'} · {item.available}{item.purpose==='workshop.v1'?' h':''} available</Text><ArrowUpRight size={14}/></Link>
        </div>
        <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
          <Hint>{item.why}</Hint>
          {item.conversation && (
            <Link
              to={`/agent?thread=${encodeURIComponent(item.conversation)}`}
              className="inline-flex min-h-11 shrink-0 items-center gap-2 self-start rounded-md focus-visible:outline-offset-2 sm:self-center"
            >
              <MessageCircle size={16} aria-hidden="true" />
              <Text variant="body" weight="medium">Open in Chat</Text>
            </Link>
          )}
        </div>
        <ReviewActions key={item.reference??item.action} id={id} item={item}/>
      </Surface>))}
  </section>;
}
