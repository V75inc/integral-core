import { useState, useRef, useEffect } from 'react';
import { Button } from '../ui';
import apiClient from '../../api/client';
import './FollowThrough.css';

export type Progress = {
  reference: string; revision: number; target: number; observed: number; note: string;
  stage: 'suggested'|'committed'|'observed'|'dismissed'; advice: string; recorded: number;
};

export function FollowThrough({ workspace, progress: p, resource, available }: {
  workspace: string; progress: Progress; resource: string; available: number;
}) {
  const [form, setForm] = useState<'target'|'report'>();
  const [error,setError] = useState('');
  const [busy,setBusy] = useState(false);
  const [base,setBase] = useState(p.revision);
  const lock = useRef(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLElement>();
  const cancel = () => {setForm(undefined);setError('');requestAnimationFrame(()=>trigger.current?.focus())};
  useEffect(()=> {
    if (form) root.current?.querySelector('input')?.focus();
  },[form]);
  function open(kind: 'target'|'report') {
    setBase(p.revision); trigger.current = document.activeElement as HTMLElement;
    setError(''); setForm(kind);
  }
  async function save(kind:string, quantity=0, note='') {
    if (lock.current) return;
    lock.current=true;setBusy(true);setError('');
    try {
      await apiClient.put('/workspaces/'+encodeURIComponent(workspace)+'/features/synergy',
        {progress:kind,reference:p.reference,revision:form ? base : p.revision,quantity,note});
      setForm(undefined);
      window.dispatchEvent(new Event('synergy-progress'));
      root.current?.focus({preventScroll:true});
    } catch {
      setError('Could not confirm the change. Review the latest sources and try again.');
    } finally { lock.current=false;setBusy(false) }
  }
  const review = p.stage==='observed';
  return <div ref={root} tabIndex={-1} className="sf-follow" aria-label="Private follow-up" role="group">
    <div role="status">
      <strong>{resource} · {p.target} needed · {available} offered</strong>
      <p>{p.advice}</p>
      {review && <p>{new Date(p.recorded*1000).toLocaleDateString()} · Your report — {p.note}</p>}
    </div>
    {form ? <form onKeyDown={e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();cancel()}}}
      onSubmit={e=>{e.preventDefault();const fields=new FormData(e.currentTarget);void save(form,Number(fields.get('quantity')),String(fields.get('note')||'').trim())}}>
      <label>{form==='target'?'How many do you now need?':'How many did you actually receive?'}
        <input name="quantity" type="number" inputMode="numeric" step={1} required min={form==='target'?1:0} max={1000000}
          defaultValue={form==='target'?p.target:review?p.observed:undefined} />
      </label>
      {form==='report' && <label>What did you observe?<textarea name="note" rows={2} maxLength={300} required /></label>}
      <p>{form==='target'?'Revises your private plan and reopens this suggestion. The original request stays unchanged.':'Saved privately as your observation. No one else is contacted.'}</p>
      <div className="sf-respond">
        <Button type="submit" variant="primary" disabled={busy||base!==p.revision}>{form==='target'?'Update plan':'Save report'}</Button>
        <Button type="button" variant="ghost" disabled={busy} onClick={cancel}>Cancel</Button>
      </div>
      {base!==p.revision && <p role="alert">This plan changed. Cancel to review the latest version.</p>}
    </form> : <div className="sf-respond">
      {p.stage==='suggested' ? <>
        <Button variant="outline" disabled={busy} onClick={()=>save('commit')}>I’ll coordinate</Button>
        <Button variant="ghost" disabled={busy} onClick={()=>open('target')}>Revise need</Button>
        <Button variant="ghost" disabled={busy} onClick={()=>save('dismiss')}>Pass</Button>
      </> : <>
        {p.stage!=='dismissed' && <Button variant="outline" disabled={busy} onClick={()=>open('report')}>{review?'Update report':'Record result'}</Button>}
        <Button variant="ghost" disabled={busy} onClick={()=>save('reset')}>Reopen</Button>
      </>}
    </div>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
