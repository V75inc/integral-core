import { SynergyIcon } from '../../lib/synergyIdentity';
import { Link } from 'react-router-dom';
import { SynergyGoals, type GoalRecords } from './SynergyGoals';
import { useEffect, useState, type ReactNode } from 'react';
import { ArrowLeft, ShieldCheck } from 'lucide-react';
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
    apiClient.get<SynergyStatus>(endpoint(id) + '?edit=true', {signal: controller.signal})
      .then(() => { if (!controller.signal.aborted) setAdmittedId(id); })
      .catch(() => { if (!controller.signal.aborted) setAdmittedId(undefined); });
    return () => controller.abort();
  }, [id, open]);
  return open && admittedId === id;
}
type Guidance = {guardrails?:string[];context?:string[];outcome:string;priorities?:string;measure?:string};
type Policy = {
  goal_track?: string;
  parallel_guidance?:Guidance[];
  parallel_goals?:string[]; daily_reviews?:number|'unlimited';
  intent?:string; priorities?:string; measure?:string; revisit?:boolean; cloud_review?:boolean; watch_sources?:boolean;
  enabled: boolean; purpose: string; identity: string; needs: boolean; offers: boolean;
  suggest: boolean; spare: number; inbox: boolean; chat: boolean; first: string;
  operation: string; execute: boolean; dry_run: boolean; external: boolean;
};
type PurposeLabels = {
  title:string; left:string; right:string; pluralLeft:string; pluralRight:string;
  unit:string|null; question:string; notation?:'plain'|'plural'|'suffix';
};
export type SynergyStatus = {
  records?: GoalRecords;
  recordsOnly?: boolean;
  discovery?:{fieldOnly?:boolean;defaultIntent?:string;model:string;calls:number|null;parallelGoals?:boolean;independentGuidance?:boolean;purposeTrack?:string;nativeGoalTrack?:string;outcomeTrack?:string;excerpts?:number;sources?:({id?:string;track:string;type:string}|null)[]};
  labels?:PurposeLabels;
  version: string; policy: Policy; owner: boolean; running: boolean; expires: number;
  linkedRequests?:boolean; vocabularyModel?: string; operations?: string[]; reviewer: string; actionsAllowed?: boolean; inboxAllowed?: boolean; chatOffer?: {title:string;consent:string}|null; status: null | { last: number; sweeps: number; route: string; discovery?:string };
};
export type Suggestion = {
  historical?:boolean;
  outcomeId?:string; goalIndex?:number;
  evidence?:string[]; uncertainty?:string; nextDecision?:string; countercheck?:string;
  comparison?:{first:[number,number];second:[number,number]};
  related?:{title:string;path:string;kind:'Approach'|'Decision'}[];
  labels?:PurposeLabels; marker?:string|null; aliasReview?:boolean;
  purpose: string; reference?: string; requestTitle?:string;offerTitle?:string;message?:string;
  progress?:import('./FollowThrough').Progress;
  request: string; offer: string; why: string; resource:string; requested: number|null; available: number|null; action: string; conversation?: string;
};
export type Goal = {
  outcomeStates?:string[]; outcomeReviews?:(Goal['review']|null)[]; outcomeIds?:string[];
  goalPaths?:string[];goalTrack?:string;
  guidance?:Guidance[]; outcomes?:string[]; ongoing?:boolean;
  evidenceTrack?:string; followUp?:boolean; reviewsLeft?:number;
  review?:{
    checked:boolean; candidates:number;
    sources:Array<{title:string; path:string; added?:boolean}>;
    retired?:{title:string; test:string};
  };
  intent?:string; target?:string; focus?:string; priorities?:string; measure?:string;
  scope?:{tracks?:number;excerpts?:number};
  discovery?:string;selected?:boolean;controlled?:boolean;title:string;path:string;labels?:PurposeLabels};
export type Gap = Pick<Suggestion,'marker'|'request'|'requestTitle'|'requested'|'resource'>;
type Field = {goal?:Goal;gaps?:Gap[];enabled: boolean; proposal?: null | Suggestion; others?: Suggestion[]};

const states:Record<string,string>={
  waiting:'Waiting for eligible sources.',
  pending:'Review pending. Only completed reviews can suggest connections.',
  suggested:'Review the suggested connections in the Field.',
  no_active_goals:'Activate an outcome to start discovery. Draft, paused and retired outcomes stay out of review.',
  no_match:'The latest review found no new connection for this purpose.',
  ungrounded:'DeepSeek could not verify the supporting text for a new suggestion.',
  unavailable:'DeepSeek could not complete this review. No new connection was published.',
  stale:'The sources changed during review. Waiting for the next check.',
  daily_limit:'Daily review limit reached. New evidence waits until 00:00 UTC while access remains active.',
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

export function SynergySettings({id, close, back, example}: {id:string; close:()=>void; back?:()=>void; example?:Goal}) {
  const [snapshot,setSnapshot]=useState<SynergyStatus>();
  const [notes,setNotes]=useState<Partial<Guidance>[]>();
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
    apiClient.get<SynergyStatus>(endpoint(id)+'?edit=true',{signal:controller.signal})
      .then(({data})=>{if(!controller.signal.aborted){setSnapshot(data);setDraft(data.policy);setSelection(undefined);setNotes(undefined);}})
      .catch(()=>{if(!controller.signal.aborted)setError('Workspace configuration unavailable. Check your access or reopen settings.');});
    return ()=>controller.abort();
  },[id]);
  const edit=(patch:Partial<Policy>)=>{
    if(draft)setDraft({...draft,...patch}); setSaved(''); setError('');
  };
  const nativeTrack = draft?.goal_track || (!draft?.intent ? snapshot?.discovery?.outcomeTrack ?? snapshot?.discovery?.nativeGoalTrack : undefined);
  const broad = nativeTrack ? undefined : snapshot?.discovery?.defaultIntent;
  const unchanged = snapshot?.discovery?.fieldOnly && snapshot.running &&
    notes===undefined && JSON.stringify(draft) === JSON.stringify(snapshot.policy);
  const rawIntent = draft?.intent?.trim() ?? '';
  const isBroad = !!broad && (!rawIntent || rawIntent === broad);
  const purpose = (isBroad ? broad : rawIntent) ?? '';
  const extra = draft?.parallel_goals ?? [];
  const outcomes = [purpose,...extra.map(v=>v.trim())];
  const guidance:Partial<Guidance>[]=notes ?? extra.map(value=>draft?.parallel_guidance?.find(g=>g.outcome===value)??{});
  const bound=extra.map((outcome,i)=>({
    outcome:outcome.trim(),priorities:guidance[i]?.priorities?.trim()||undefined,measure:guidance[i]?.measure?.trim()||undefined,
  })).filter(g=>g.priorities || g.measure);
  const changeGoals = (goals:string[], focus?:number,removed?:number) => {
    setNotes(guidance.filter((_,i)=>removed!==i));
    edit({parallel_goals:goals.length ? goals : undefined, cloud_review:false});
    if(focus!==undefined) requestAnimationFrame(()=>{
      document.getElementById(focus<0?'synergy-add-goal':'synergy-extra-'+focus)?.focus();
    });
  };
  const reviewOptions = snapshot?.discovery?.fieldOnly && snapshot.discovery.calls===null;
  async function setup() {
    if(!snapshot || busy) return false;
    setBusy(true); setError(''); setSaved('');
    try {
      const {data}=await apiClient.put<SynergyStatus>(endpoint(id),{version:snapshot.version,setup:snapshot.recordsOnly?'outcomes':'goals'});
      if(!data.records?.installed || !(data.records.tracks.outcome || data.records.tracks.goal)) throw new Error();
      setSnapshot(data);
      setSaved('Outcome tracking is ready. Discovery settings are unchanged.');
      return true;
    } catch {
      setError('Could not verify the Outcomes track. Reopen settings and check for conflicting track names or permissions.');
      return false;
    } finally { setBusy(false); }
  }
  async function save() {
    if(!snapshot||!draft||busy||unchanged||(draft.enabled&&needsReview))return;
    setError('');setBusy(true);
    try {
      const {data}=await apiClient.put<SynergyStatus>(endpoint(id),{
        version:snapshot.version,
        ...(records?.installed ? {goal:goal && draft.enabled ? {id:goal.id,version:goal.version} : null} : {}),
        policy:nativeTrack
          ? {...draft,goal_track:nativeTrack,intent:'',watch_sources:Boolean(sources && draft.enabled && draft.cloud_review)}
          :snapshot.discovery?{...draft,intent:purpose,parallel_guidance:bound.length?bound:undefined,parallel_goals:extra.length ? outcomes.slice(1) : undefined,priorities:draft.priorities?.trim()||undefined,measure:draft.measure?.trim()||undefined,watch_sources:Boolean(snapshot.discovery.sources && draft.enabled && draft.cloud_review)}:draft,...(draft.chat?{consent:snapshot.chatOffer?.consent}:{})});
      setSnapshot(data);setDraft(data.policy);setSelection(undefined);setNotes(undefined);
      setSaved(data.running?'Saved. Observation enabled.':data.policy.enabled?'Saved. Observation is paused.':'Saved. Observation is off.');
      window.dispatchEvent(new Event('workspace-feature-refresh'));
    } catch {setError('Could not confirm these settings. Reopen Synergy to check the current permissions and version.');}
    finally{setBusy(false);}
  }
  const labels = snapshot?.labels;
  const sources=snapshot?.discovery?.sources;
  const missing=!draft?.enabled ? '' :
    needsReview ? 'Review your goal selection.' :
    [draft.priorities,draft.measure,...guidance.flatMap(g=>[g.priorities,g.measure])].some(value=>value && /[\r\n]/.test(value)) ? 'Keep each purpose field to one line.' :
    !nativeTrack && snapshot?.discovery && (purpose.length<5 || /[\r\n]/.test(purpose)) ? 'Enter a purpose in one paragraph.' :
    extra.some(v=>v.trim().length<5 || /[\r\n]/.test(v)) ? 'Describe each goal in one line.' :
    new Set(outcomes.map(x=>x.toLowerCase())).size !== outcomes.length ? 'Give each goal a different outcome.' :
    reviewOptions && !draft.daily_reviews ? 'Choose how often Synergy can review new information.' :
    sources && !(draft.needs || draft.offers) ? 'Select a source to watch.' :
    sources && !draft.cloud_review ? 'Confirm review of the selected sources.' :
    sources && !draft.suggest ? 'Allow suggestions in the Field.' :
    sources ? '' :
    snapshot?.discovery && !draft.cloud_review ? 'Allow the DeepSeek review to continue.' :
    !(draft.needs && draft.offers && draft.suggest) ? 'Select both sources and allow suggestions.' : '';

  return <Modal open onClose={close} title={nativeTrack ? "Synergy" : example?.controlled || snapshot?.discovery?.fieldOnly ? "Purpose and access" : "Synergy"} titleIcon={<SynergyIcon size={17} aria-hidden/>}>
    <Modal.Body>
      {back && <div><Button size="sm" variant="ghost" icon={<ArrowLeft size={14}/>} onClick={back}>Workspace settings</Button></div>}
      {!snapshot && !error && <div role="status">Loading settings…</div>}
      {snapshot?.recordsOnly && example?.controlled ? <section className="space-y-4" aria-label="Purpose and access">
        <Text as="p" variant="label" tone="muted">Fictional example · Read only</Text>
        {([
          ['Desired outcome',example.title], ['What matters',example.focus],
          ['Signs of progress',example.target], ['Question to investigate',example.intent],
        ] as const).map(([label,value])=>value && <div key={label}>
          <Text as="p" variant="heading-sm">{label}</Text>
          <Text as="p" variant="body-sm">{value}</Text>
        </div>)}
        <div><Text as="p" variant="heading-sm">Access and autonomy</Text>
          <Hint>Two approved excerpts. This example can only display a connection in the Field. Live AI, alerts and execution are off.</Hint>
        </div>
      </section> : snapshot?.recordsOnly && records && <>
        <SynergyGoals outcomeSetup records={records} selected="none" busy={busy} setup={setup} close={close} change={()=>{}}/>
        <Hint>Discovery is off. An outcome and its permitted sources need separate approval.</Hint>
      </>}
      {draft && snapshot && !snapshot.recordsOnly && <>
        {nativeTrack && snapshot.owner && <Text as="p" variant="body" tone="muted">
          Synergy follows active outcomes in <Link to={'/tracks/'+nativeTrack} onClick={close}
            className="font-medium text-[var(--link)] hover:underline focus-visible:ring-2">Outcomes</Link>.
          Edit or pause an outcome there. If none are active, discovery waits.
        </Text>}
        {!nativeTrack && snapshot.discovery && <section className="space-y-2">
          <div className="flex min-h-11 items-center justify-between gap-2 flex-wrap">
            <label htmlFor="synergy-purpose"><Text variant="heading-sm">{snapshot.discovery.independentGuidance && !!extra.length?'Goal 1':'Purpose'}</Text></label>
            {broad && (isBroad
              ? <Text variant="label" tone="muted">Broad discovery</Text>
              : snapshot.owner && <Button type="button" size="sm" variant="ghost" disabled={busy}
                  onClick={()=>{
                    edit({intent:'',priorities:'',measure:'',cloud_review:false});
                    document.getElementById('synergy-purpose')?.focus();
                  }}>Use broad discovery</Button>)}
          </div>
          <Textarea id="synergy-purpose" rows={3} maxLength={280} disabled={!snapshot.owner || busy}
            aria-describedby="synergy-scope" value={draft.intent === broad ? '' : (draft.intent ?? '')}
            placeholder="What outcome do you want?"
            onChange={e=>edit({intent:e.target.value,cloud_review:false})}/>
          {(['priorities','measure'] as const).map(key=><div key={key} className="space-y-1">
            <label htmlFor={'synergy-'+key}><Text variant="body-sm" weight="medium">
              {key==='priorities'?'What matters':'Signs of progress'} (optional)
            </Text></label>
            <Textarea id={'synergy-'+key} rows={2} maxLength={180} disabled={!snapshot.owner||busy}
              value={draft[key]??''} onChange={event=>edit({[key]:event.target.value,cloud_review:false})}
              placeholder={key==='priorities'?'What should guide the search?':'What would tell you this is working?'}/>
          </div>)}
          <Hint>These details guide discovery. They grant no access or authority to act.</Hint>
          {snapshot.discovery.parallelGoals && <>
            {extra.map((value,index)=><div key={index} className="space-y-1">
              <div className="flex items-center justify-between gap-2">
                <label htmlFor={'synergy-extra-'+index}><Text variant="body-sm" weight="medium">Goal {index+2}</Text></label>
                {snapshot.owner && <Button type="button" size="sm" variant="ghost" disabled={busy}
                  aria-label={'Remove goal '+(index+2)}
                  onClick={()=>changeGoals(extra.filter((_,i)=>i!==index), index<extra.length-1 ? index : -1,index)}>Remove</Button>}
              </div>
              <Textarea rows={2} maxLength={180} id={'synergy-extra-'+index} value={value}
                onChange={e=>changeGoals(extra.map((text,i)=>i===index?e.target.value:text))}
                disabled={!snapshot.owner||busy} placeholder="What else should Synergy look for?"/>
              {snapshot.discovery?.independentGuidance && <details className="sf-goal-options">
                <Text as="summary" variant="body" tone="muted" className="flex min-h-11 items-center cursor-pointer">
                  <span className="mr-2" aria-hidden>›</span>Priorities and progress for goal {index+2}
                </Text>
                {(['priorities','measure'] as const).map(field=><div key={field} className="space-y-1 py-1">
                  <label htmlFor={'goal-'+index+'-'+field}><Text variant="body-sm" weight="medium">
                    {field==='priorities'?'What matters':'Signs of progress'} for goal {index+2} (optional)
                  </Text></label>
                  <Textarea id={'goal-'+index+'-'+field} rows={2} maxLength={180} disabled={!snapshot.owner||busy}
                    value={guidance[index]?.[field]??''} onChange={e=>{
                      const updated=extra.map((_,i)=>guidance[i]??{});
                      updated[index]={...updated[index],[field]:e.target.value};
                      setNotes(updated);edit({cloud_review:false});
                    }}/>
                </div>)}
              </details>}
            </div>)}
            {snapshot.owner &&
              <Button id="synergy-add-goal"  type="button" size="sm" variant="ghost" disabled={busy || extra.some(value=>!value.trim())}
                onClick={()=>changeGoals([...extra,''],extra.length)}>Add goal</Button>}
            {!!extra.length && <Hint>{snapshot.discovery.independentGuidance ? 'Each goal has its own priorities. All goals use the same approved sources.' : 'All goals share the same sources. The priorities and measure above apply to the first goal.'}</Hint>}
          </>}
          {sources ? <div id="synergy-scope"><Hint>{isBroad
            ? broad
            : 'Synergy reviews the selected evidence again when you change your purpose. Keep private details out.'}</Hint></div> : <>
          <div id="synergy-scope"><Hint>{isBroad ? broad : "Use a short paragraph without private information."} Ollama Cloud receives this purpose, priorities, measures and up to {snapshot.discovery.excerpts} approved excerpts. Each review uses up to two calls, with a limit of {snapshot.discovery.calls} calls for this installation.</Hint></div>
          <Toggle checked={!!draft.cloud_review} disabled={!snapshot.owner || busy || !draft.enabled || purpose.length<5}
            onChange={cloud_review=>edit({cloud_review})}>Allow DeepSeek to review this purpose and approved excerpts</Toggle>
          </>}
        </section>}
        {!nativeTrack && records && snapshot.owner && <details className="sf-basis" open={!!records.bound || needsReview || !!goal || undefined}>
          <summary className="cursor-pointer min-h-11 py-3">{records.bound?'Approved outcome':'Link an existing goal (optional)'}</summary>
          <SynergyGoals records={records} selected={active} close={close}
            busy={busy} setup={setup} change={value=>{setSelection(value);edit({cloud_review:false});}}/>
        </details>}
        <Surface tone="panel-2" radius="card" padding="md" className="space-y-1">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <Text variant="heading-sm">{sources ? 'Ongoing review' : labels?.title ?? 'Connect related records'}</Text>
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
            onChange={enabled=>edit({enabled,...(!enabled?{execute:false,dry_run:true,inbox:false,chat:false,revisit:false,...(snapshot.discovery?{cloud_review:false}:{})}:{})})}>Enable Synergy</Toggle>
          {snapshot.status && <Hint>Last check · {new Date(snapshot.status.last*1000).toLocaleString()}</Hint>}
          {!sources && snapshot.status?.discovery && <Hint>{discoveryStatus(snapshot.status.discovery)}</Hint>}
          {!snapshot.owner && <Hint>The workspace owner must authorize these sources. An admin can stop it.</Hint>}
        </Surface>
        <section>
          <Text variant="heading-sm">What should Synergy watch?</Text>
          <Hint>{!sources && snapshot.reviewer+' · '}Review expires {new Date(snapshot.expires*1000).toLocaleString()}.</Hint>
          {snapshot.linkedRequests && <Hint>Each check covers up to 8 {labels?.pluralLeft ?? 'sources'} among 25 entries linked to the approved goal.</Hint>}
          {sources && snapshot.discovery ? <>
            {sources.map((source,i)=><Toggle key={i} checked={i?draft.offers:draft.needs}
              disabled={!source || !snapshot.owner || busy}
              onChange={value=>edit({...(i?{offers:value}:{needs:value}),cloud_review:false})}>
              {source ? source.track+(source.type===source.track?'':' · '+source.type) : 'Source unavailable'}
            </Toggle>)}
            <Toggle checked={!!draft.revisit} disabled={!snapshot.owner || busy || !draft.enabled}
              onChange={revisit=>edit({revisit,cloud_review:false})}>
              Look for counterexamples before new evidence arrives
            </Toggle>
            <Hint>Synergy can check older evidence once more for reasons to change its advice.</Hint>
            {reviewOptions && <div className="space-y-1 py-2">
              <Text variant="body-sm" weight="medium">Daily review limit</Text>
              <AppSelect variant="field" aria-label="Daily review limit"
                value={String(draft.daily_reviews??'')} disabled={busy || !snapshot.owner}
                placeholder="Choose a limit"
                options={[...[1,2,3,4].map(n=>({value:String(n),label:n+' '+(n===1?'review':'reviews')+' per UTC day'})),{value:'unlimited',label:'No daily limit'}]}
                onValueChange={value=>edit({daily_reviews:value==='unlimited'?'unlimited':Number(value),cloud_review:false})}/>
              {draft.daily_reviews==='unlimited' && <Hint>New activity can use paid model calls until you pause Synergy or access expires.</Hint>}
            </div>}
            <Hint>Synergy checks for changes every minute. {snapshot.discovery.outcomeTrack ? 'Each review sends one active outcome, its guardrails, its success measure and up to 12 entries from its chosen sources to Ollama Cloud.' : 'Each review shares your goals, priorities, measures and up to 12 entries with Ollama Cloud.'} {snapshot.discovery.calls!=null && <>Up to {Math.floor(snapshot.discovery.calls/2)} reviews per UTC day. </>}Each review uses up to two calls.</Hint>
            <details className="sf-goal-options text-sm"><summary className="cursor-pointer flex items-center min-h-11"><span aria-hidden className="mr-2">›</span>Which entries qualify?</summary>
              <Hint>Only text from approved sources. Titles over 130 characters, bodies over 640 characters and attachments are excluded. Review identity · {snapshot.reviewer}.</Hint>
            </details>
            <Toggle checked={!!draft.cloud_review} disabled={busy || !draft.enabled || !snapshot.owner || (!nativeTrack && purpose.length<5) || !(draft.needs || draft.offers)}
              onChange={cloud_review=>edit({cloud_review})}>{nativeTrack ? 'Allow DeepSeek to review active outcomes and their selected sources as they change' : 'Allow DeepSeek to review current and future entries in the selected sources'}</Toggle>
          </> : snapshot.discovery ? <Toggle checked={draft.needs && draft.offers} onChange={value=>edit({needs:value,offers:value})}>Read both approved sources</Toggle> :
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4">
            <Toggle checked={draft.needs} onChange={needs=>edit({needs})}>Read {labels?.pluralLeft ?? 'requests'}</Toggle>
            <Toggle checked={draft.offers} onChange={offers=>edit({offers})}>Read {labels?.pluralRight ?? 'offers'}</Toggle>
          </div>}
          <Toggle checked={draft.suggest} onChange={suggest=>edit({suggest})}>Show permitted suggestions in the Field</Toggle>
          {labels?.unit !== null && <AppSelect variant="field" aria-label="Match threshold" value={String(draft.spare)} onValueChange={v=>edit({spare:Number(v)})}
            options={[{value:'0',label:'Cover the requested quantity'},{value:'1',label:'Keep at least one spare'},{value:'2',label:'Keep at least two spare'}]}/>}
        </section>
        {snapshot.discovery?.fieldOnly ? <Hint>Private Field only. Chat, Inbox and actions are off.</Hint> : <section>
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
        </section>}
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
        {snapshot?.recordsOnly ? <Button variant="outline" disabled={busy} onClick={close}>Done</Button> :
          <Button variant="primary" loading={busy} disabled={!draft||!!unchanged||!!missing||busy||(!snapshot?.owner&&draft.enabled)} onClick={save}>Save Synergy</Button>}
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

export function useSynergyField(id:string, viewerScope = id, quiet = false) {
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
        // Allow a slower authorised projection, without extending its lifetime.
        // The ten seconds include time spent waiting on the network.
        const r=await apiClient.get<Field>(endpoint(id),{signal:current.signal,timeout:8000,headers:{'Cache-Control':'no-store'},
          ...(quiet ? {__suppressSystemNotify:true} : {})});
        if(serial!==run)return;
        const remaining=10000-(performance.now()-started);
        if(remaining<=0)throw Error('stale');
        failures=0;
        setResult({scope, value:r.data});setIssue(undefined);
        window.clearTimeout(expiry);
        if(r.data.enabled){
          expiry=window.setTimeout(()=>setResult(undefined),remaining);
          // For a slow read start revalidation early enough to avoid a blank
          // map. Keep at least a second of quiet and one request in flight.
          poll=window.setTimeout(read,Math.max(1000, Math.min(4000, remaining-5100)));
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
  },[id,scope,reload,quiet]);
  return {
    data,
    issue,
    reload: () => {
      setIssue(undefined);
      retry(n => n + 1);
    },
  };
}
