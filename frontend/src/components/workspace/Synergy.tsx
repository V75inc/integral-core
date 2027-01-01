import { SynergyGoals, type GoalRecords } from './SynergyGoals';
import { useEffect, useState, type ReactNode } from 'react';
import { ArrowLeft, Network, ShieldCheck } from 'lucide-react';
import apiClient from '../../api/client';
import { Surface, Text, Textarea } from '../../ui';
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
  intent?:string; cloud_review?:boolean; watch_sources?:boolean;
  enabled: boolean; purpose: string; identity: string; needs: boolean; offers: boolean;
  suggest: boolean; spare: number; inbox: boolean; chat: boolean; first: string;
  operation: string; execute: boolean; dry_run: boolean; external: boolean;
};
type PurposeLabels = {
  title:string; left:string; right:string; pluralLeft:string; pluralRight:string;
  unit:string|null; question:string; notation?:'plain'|'plural'|'suffix';
};
type Status = {
  records?: GoalRecords;
  discovery?:{defaultIntent?:string;model:string;calls:number;excerpts?:number;sources?:({track:string;type:string}|null)[]};
  labels?:PurposeLabels;
  version: string; policy: Policy; owner: boolean; running: boolean; expires: number;
  linkedRequests?:boolean; vocabularyModel?: string; operations?: string[]; reviewer: string; actionsAllowed?: boolean; inboxAllowed?: boolean; chatOffer?: {title:string;consent:string}|null; status: null | { last: number; sweeps: number; route: string; discovery?:string };
};
export type Suggestion = {
  evidence?:string[]; uncertainty?:string; nextDecision?:string;
  labels?:PurposeLabels; marker?:string|null; aliasReview?:boolean;
  purpose: string; reference?: string; requestTitle?:string;offerTitle?:string;message?:string;
  progress?:import('./FollowThrough').Progress;
  request: string; offer: string; why: string; resource:string; requested: number|null; available: number|null; action: string; conversation?: string;
};
export type Goal = {
  intent?:string; target?:string; focus?:string;
  scope?:{tracks?:number;excerpts?:number};
  discovery?:string;title:string;path:string;labels?:PurposeLabels};
export type Gap = Pick<Suggestion,'marker'|'request'|'requestTitle'|'requested'|'resource'>;
type Field = {goal?:Goal;gaps?:Gap[];enabled: boolean; proposal?: null | Suggestion; others?: Suggestion[]};

const states:Record<string,string>={
  waiting:'Waiting for eligible sources.',
  pending:'Review pending. Only completed reviews can suggest connections.',
  suggested:'Review the suggested connections in the Field.',
  no_match:'The latest review found no new connection for this purpose.',
  ungrounded:'DeepSeek could not verify the supporting text for a new suggestion.',
  unavailable:'DeepSeek could not complete this review. No new connection was published.',
  stale:'The sources changed during review. Waiting for the next check.',
  daily_limit:'Daily review limit reached. New entries will be checked after midnight UTC.',
  budget:'This workspace has reached its approved review limit.',
};
export function discoveryStatus(state:string) {
  return states[state] ?? states.waiting;
}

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

export function SynergySettings({id, close, back}: {id:string; close:()=>void; back?:()=>void}) {
  const [snapshot,setSnapshot]=useState<Status>();
  const [draft,setDraft]=useState<Policy>();
  const [selection,setSelection] = useState<string>();
  const records = snapshot?.records;
  const active = selection ?? (records?.stale ? 'stale' : records?.selected ?? 'none');
  const goal = records?.choices.find(g=>g.id===active);
  const needsReview = active !== 'none' && !goal;
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [saved,setSaved]=useState('');
  useEffect(()=>{
    const controller=new AbortController();
    apiClient.get<Status>(endpoint(id)+'?edit=true',{signal:controller.signal})
      .then(({data})=>{if(!controller.signal.aborted){setSnapshot(data);setDraft(data.policy);setSelection(undefined);}})
      .catch(()=>{if(!controller.signal.aborted)setError('Workspace configuration unavailable. Check your access or reopen settings.');});
    return ()=>controller.abort();
  },[id]);
  const edit=(patch:Partial<Policy>)=>{
    if(draft)setDraft({...draft,...patch}); setSaved(''); setError('');
  };
  const broad = snapshot?.discovery?.defaultIntent;
  const rawIntent = draft?.intent?.trim() ?? '';
  const isBroad = !!broad && (!rawIntent || rawIntent === broad);
  const purpose = (isBroad ? broad : rawIntent) ?? '';
  async function setup() {
    if(!snapshot || busy) return false;
    setBusy(true); setError(''); setSaved('');
    try {
      const {data}=await apiClient.put<Status>(endpoint(id),{version:snapshot.version,setup:'goals'});
      if(!data.records?.installed || !data.records.tracks.goal) throw new Error();
      setSnapshot(data);
      setSaved('Goal tracking is ready. Discovery settings are unchanged.');
      return true;
    } catch {
      setError('Could not verify goal tracking. Reopen settings and check for conflicting track names or permissions.');
      return false;
    } finally { setBusy(false); }
  }
  async function save() {
    if(!snapshot||!draft||busy||(draft.enabled&&needsReview))return;
    setError('');setBusy(true);
    try {
      const {data}=await apiClient.put<Status>(endpoint(id),{
        version:snapshot.version,
        ...(records?.installed ? {goal:goal && draft.enabled ? {id:goal.id,version:goal.version} : null} : {}),
        policy:snapshot.discovery?{...draft,intent:purpose,watch_sources:Boolean(snapshot.discovery.sources && draft.enabled && draft.cloud_review)}:draft,...(draft.chat?{consent:snapshot.chatOffer?.consent}:{})});
      setSnapshot(data);setDraft(data.policy);setSelection(undefined);
      setSaved(data.running?'Saved. Observation enabled.':data.policy.enabled?'Saved. Observation is paused.':'Saved. Observation is off.');
      window.dispatchEvent(new Event('workspace-feature-refresh'));
    } catch {setError('Could not confirm these settings. Reopen Synergy to check the current permissions and version.');}
    finally{setBusy(false);}
  }
  const labels = snapshot?.labels;
  const sources=snapshot?.discovery?.sources;
  const missing=!draft?.enabled ? '' :
    needsReview ? 'Review your goal selection.' :
    snapshot?.discovery && (purpose.length<5 || /[\r\n]/.test(purpose)) ? 'Enter a purpose in one paragraph.' :
    sources && !(draft.needs || draft.offers) ? 'Select a source to watch.' :
    sources && !draft.cloud_review ? 'Confirm review of the selected sources.' :
    sources && !draft.suggest ? 'Allow suggestions in the Field.' :
    sources ? '' :
    snapshot?.discovery && !draft.cloud_review ? 'Allow the DeepSeek review to continue.' :
    !(draft.needs && draft.offers && draft.suggest) ? 'Select both sources and allow suggestions.' : '';

  return <Modal open onClose={close} title="Synergy" titleIcon={<Network size={17}/>}>
    <Modal.Body>
      {back && <div><Button size="sm" variant="ghost" icon={<ArrowLeft size={14}/>} onClick={back}>Workspace settings</Button></div>}
      {!snapshot && !error && <div role="status">Loading settings…</div>}
      {draft && snapshot && <>
        <Surface tone="panel-2" radius="card" padding="md" className="space-y-1">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <Text variant="heading-sm">{labels?.title ?? 'Connect related records'}</Text>
            <Text variant="label" tone="muted">
              {snapshot.running?(snapshot.status?'Enabled':'Awaiting first check'):snapshot.policy.enabled?'Paused':'Off'}
            </Text>
          </div>
          {snapshot.discovery
            ? <Hint>DeepSeek V4.1 Flash checks approved entries for connections that serve your purpose. It can suggest a next step but cannot take action.</Hint>
            : snapshot.vocabularyModel
            ? <Hint>DeepSeek V4.1 Flash on Ollama Cloud compares approved public terms only. Private records stay here. Suggestions require your review.</Hint>
            : <Hint>Check new records every minute. Suggestions stay in this workspace. {snapshot.operations?.includes('reserve') && 'A private hold needs your approval.'}</Hint>}
          <Toggle checked={draft.enabled} disabled={!snapshot.owner && !snapshot.policy.enabled}
            onChange={enabled=>edit({enabled,...(!enabled?{execute:false,dry_run:true,inbox:false,chat:false,...(snapshot.discovery?{cloud_review:false}:{})}:{})})}>Enable Synergy</Toggle>
          {snapshot.status && <Hint>Last completed check · {new Date(snapshot.status.last*1000).toLocaleTimeString()} · {snapshot.status.sweeps} {snapshot.status.sweeps===1?'scan':'scans'}</Hint>}
          {snapshot.status?.discovery && <Hint>{discoveryStatus(snapshot.status.discovery)}</Hint>}
          {!snapshot.owner && <Hint>The workspace owner must authorize this source pair. An admin can stop it.</Hint>}
        </Surface>
        {snapshot.discovery && <section className="space-y-2">
          <div className="flex min-h-11 items-center justify-between gap-2 flex-wrap">
            <label htmlFor="synergy-purpose"><Text variant="heading-sm">Purpose</Text></label>
            {broad && (isBroad
              ? <Text variant="label" tone="muted">Broad discovery</Text>
              : snapshot.owner && <Button type="button" size="sm" variant="ghost" disabled={busy}
                  onClick={()=>{
                    edit({intent:'',cloud_review:false});
                    document.getElementById('synergy-purpose')?.focus();
                  }}>Use broad discovery</Button>)}
          </div>
          <Textarea id="synergy-purpose" rows={3} maxLength={280} disabled={!snapshot.owner || busy}
            aria-describedby="synergy-scope" value={draft.intent === broad ? '' : (draft.intent ?? '')}
            placeholder={broad ? "Enter a mission to narrow the search" : "What should these connections help you accomplish?"}
            onChange={e=>edit({intent:e.target.value,cloud_review:false})}/>
          {sources ? <div id="synergy-scope"><Hint>{isBroad
            ? broad
            : 'Synergy looks for connections that advance this mission. Leave private details out.'}</Hint></div> : <>
          <div id="synergy-scope"><Hint>{isBroad ? broad : "Use a short paragraph without private information."} Ollama Cloud receives this purpose and up to {snapshot.discovery.excerpts} approved excerpts. Each review uses up to two calls, with a limit of {snapshot.discovery.calls} calls for this installation.</Hint></div>
          <Toggle checked={!!draft.cloud_review} disabled={!snapshot.owner || busy || !draft.enabled || purpose.length<5}
            onChange={cloud_review=>edit({cloud_review})}>Allow DeepSeek to review this purpose and approved excerpts</Toggle>
          </>}
        </section>}
        {records && snapshot.owner && <SynergyGoals records={records} selected={active} close={close}
          busy={busy} setup={setup} change={value=>{setSelection(value);edit({cloud_review:false});}}/>}
        <section>
          <Text variant="heading-sm">What should Synergy watch?</Text>
          <Hint>{snapshot.reviewer} · Review expires {new Date(snapshot.expires*1000).toLocaleString()}.</Hint>
          {snapshot.linkedRequests && <Hint>Each check covers up to 8 {labels?.pluralLeft ?? 'sources'} among 25 entries linked to the approved goal.</Hint>}
          {sources && snapshot.discovery ? <>
            {sources.map((source,i)=><Toggle key={i} checked={i?draft.offers:draft.needs}
              disabled={!source || !snapshot.owner || busy}
              onChange={value=>edit({...(i?{offers:value}:{needs:value}),cloud_review:false})}>
              {source ? source.track+(source.type===source.track?'':' · '+source.type) : 'Source unavailable'}
            </Toggle>)}
            <Hint>Synergy checks every minute for new or edited human entries and may revisit older entries in the same approved sources. Ollama Cloud receives your purpose and up to 12 entries per review. Titles over 130 characters, bodies over 640 characters and attachments are excluded. Up to {Math.floor(snapshot.discovery.calls/2)} reviews per day.</Hint>
            <Toggle checked={!!draft.cloud_review} disabled={busy || !draft.enabled || !snapshot.owner || purpose.length<5 || !(draft.needs || draft.offers)}
              onChange={cloud_review=>edit({cloud_review})}>Allow DeepSeek to review current and future entries in the selected sources</Toggle>
          </> : snapshot.discovery ? <Toggle checked={draft.needs && draft.offers} onChange={value=>edit({needs:value,offers:value})}>Read both approved sources</Toggle> :
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4">
            <Toggle checked={draft.needs} onChange={needs=>edit({needs})}>Read {labels?.pluralLeft ?? 'requests'}</Toggle>
            <Toggle checked={draft.offers} onChange={offers=>edit({offers})}>Read {labels?.pluralRight ?? 'offers'}</Toggle>
          </div>}
          <Toggle checked={draft.suggest} onChange={suggest=>edit({suggest})}>Show permitted suggestions in the Field</Toggle>
          {labels?.unit !== null && <AppSelect variant="field" aria-label="Match threshold" value={String(draft.spare)} onValueChange={v=>edit({spare:Number(v)})}
            options={[{value:'0',label:'Cover the requested quantity'},{value:'1',label:'Keep at least one spare'},{value:'2',label:'Keep at least two spare'}]}/>}
        </section>
        <section>
          <Text variant="heading-sm">Where should I hear about it?</Text>
          <Hint>One alert per opportunity. The first enabled channel with permission takes priority.</Hint>
          {snapshot.chatOffer ? <>
            <Toggle checked={draft.chat} disabled={!draft.enabled||!snapshot.owner} onChange={chat=>edit({chat})}>Chat · {snapshot.chatOffer.title}</Toggle>
            <Hint>I agree to receive notices here. The fact a notice arrived stays in my chat history even after evidence expires.</Hint>
          </> : <Toggle checked={false}>Chat · Verified sender required</Toggle>}
          <Toggle checked={draft.inbox} disabled={!draft.enabled||snapshot.inboxAllowed === false} onChange={inbox=>edit({inbox})}>Notify me in Inbox</Toggle>
          <Hint>Inbox keeps a neutral notice even if access changes. Evidence is checked again when opened.</Hint>
          {draft.chat && snapshot.chatOffer && draft.inbox && snapshot.inboxAllowed !== false && <AppSelect variant="field" aria-label="Preferred order" value={draft.first} onValueChange={first=>edit({first})}
            options={[{value:'chat',label:'Chat first, then Inbox'},{value:'inbox',label:'Inbox first, then Chat'}]}/>}
        </section>
        {snapshot.actionsAllowed !== false && <section className="space-y-1">
          <Text variant="heading-sm">What may Synergy do?</Text>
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
        <span role="status"><Text variant="body-sm">{missing||saved}</Text></span>
        <Button variant="primary" loading={busy} disabled={!draft||!!missing||busy||(!snapshot?.owner&&draft.enabled)} onClick={save}>Save Synergy</Button>
      </div>
    </Modal.Footer>
  </Modal>;
}

const outcomes:Record<string,string>={held:'Offer held privately',released:'Hold released',declined:'Request declined',dismissed:'Review dismissed',flag:'Flagged for private review',approval_required:'Human approval required · No reservation made',denied:'Action withheld · No grant',preview:'Dry run · No action taken'};

export function ReviewActions({id,item}:{id:string;item:Suggestion}) {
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

export function useSynergyField(id:string, viewerScope = id) {
  const [result,setResult]=useState<{scope:string; value:Field}>();
  const scope = JSON.stringify([id,viewerScope]);
  const data = result?.scope === scope ? result.value : undefined;
  const [issue,setIssue]=useState<string>();
  const [reload,retry]=useState(0);
  useEffect(()=>{
    if(!id)return;
    let run=0, expiry=0, poll=0, failures=0;
    let current:AbortController|undefined;
    const clear=()=>{run++;current?.abort();window.clearTimeout(expiry);window.clearTimeout(poll);setResult(undefined);};
    const read=async()=>{
      if(document.hidden || !navigator.onLine){
        clear();
        if(!navigator.onLine)setIssue('You’re offline. Reconnect to see current suggestions.');
        return;
      }
      const serial=++run;
      current?.abort();current=new AbortController();
      const started=performance.now();
      try{
        const r=await apiClient.get<Field>(endpoint(id),{signal:current.signal,timeout:5000,headers:{'Cache-Control':'no-store'}});
        if(serial!==run)return;
        const remaining=10000-(performance.now()-started);
        if(remaining<=0)throw Error('stale');
        failures=0;
        setResult({scope, value:r.data});setIssue(undefined);
        window.clearTimeout(expiry);
        if(r.data.enabled){
          expiry=window.setTimeout(()=>setResult(undefined),remaining);
          poll=window.setTimeout(read,4000);
        }
      }catch(e){
        if(serial!==run)return;
        // Clear the suggestion and recipient-only path immediately, even during recovery.
        clear();
        const status=(e as {response?:{status?:number}}).response?.status;
        if(status===401 || status===403 || status===404){
          setIssue('The Field is unavailable for this account.');
          return;
        }
        if((status===undefined || status>=500) && failures<3){
          setIssue('Synergy is temporarily unavailable. Retrying…');
          poll=window.setTimeout(read,2000*2**failures);
          failures++;
        }else{
          setIssue('Synergy is unavailable. Please try again.');
        }
      }
    };
    const reset=()=>{clear();failures=0;setIssue(undefined);void read();};
    function refresh(){window.clearTimeout(poll);void read()}
    window.addEventListener('synergy-progress',refresh);
    const signals=['workspace-feature-refresh','focus','offline','online','pageshow'];
    for(const s of signals)window.addEventListener(s,reset);
    document.addEventListener('visibilitychange',reset);
    window.addEventListener('pagehide',clear);
    void read();
    return ()=>{clear();window.removeEventListener('synergy-progress',refresh);for(const s of signals)window.removeEventListener(s,reset);document.removeEventListener('visibilitychange',reset);window.removeEventListener('pagehide',clear);};
  },[id,scope,reload]);
  return {data,issue,reload:()=>retry(n=>n+1)};
}
