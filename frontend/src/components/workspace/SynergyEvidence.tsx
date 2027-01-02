import { useRef, useState } from 'react';
import { entriesApi } from '../../api/entries';
import { entryTypesApi } from '../../api/entryTypes';
import { Input, Text, Textarea } from '../../ui';
import { Button, Modal } from '../ui';

// This shortcut only exists on the private Field for the owner's approved
// native source. The normal entry API enforces create permission and schema.
export function AddEvidence({ track, refresh }: { track?: string; refresh: () => void }) {
  const [draft, setDraft] = useState<{ track: string; title: string; source: string; body: string }>();
  const title = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [receipt, setReceipt] = useState('');
  const current = useRef(track);
  current.current = track;

  function close() {
    if (!busy) setDraft(undefined);
  }

  async function save() {
    if (!draft || busy || !draft.title.trim() || !draft.source.trim() || draft.track !== track) return;
    setBusy(true);
    setError('');
    try {
      const types = await entryTypesApi.list({ track_id: track });
      const targets = types.filter(t => t.name.toLowerCase() === 'evidence' && (!t.track_id || t.track_id === track));
      if (current.current !== track || targets.length !== 1) {
        setError('Check access to the Evidence source before saving.');
        return;
      }
      await entriesApi.create({
        track_id: track, type: 'evidence', type_id: targets[0].id,
        title: draft.title.trim(), body: draft.body.trim(),
        custom_fields: { source: draft.source.trim() },
      });
      setDraft(undefined);
      setReceipt(track);
      refresh();
    } catch {
      setError('Save could not be confirmed. Check the Evidence track before retrying. Your draft is still here.');
    } finally {
      setBusy(false);
    }
  }

  return <>
    {track && <Button type="button" variant="outline" size="sm" onClick={() => {
      setDraft({track, title:'', source:'', body:''});
      setError('');
      setReceipt('');
    }}>Add evidence</Button>}
    {track && receipt === track && <Text variant="body-sm" tone="muted" role="status">
      Evidence saved for review.
    </Text>}
    {draft && <Modal open onClose={close} title="Add evidence" initialFocusRef={title}>
      <Modal.Body>
        <div className="space-y-4">
          <Text as="p" variant="body-sm" tone="muted">
            Use fictional information here. DeepSeek on Ollama Cloud can review the observation and details. The source reference stays local.
          </Text>
          <div className="space-y-1">
            <label htmlFor="sf-observation"><Text variant="body-sm" weight="medium">Observation</Text></label>
            <Input id="sf-observation" ref={title} required disabled={busy} maxLength={130}
              placeholder="What did you notice?" value={draft.title}
              onChange={e => setDraft({...draft, title:e.target.value})} />
          </div>
          <div className="space-y-1">
            <label htmlFor="sf-details"><Text variant="body-sm" weight="medium">Details (optional)</Text></label>
            <Textarea id="sf-details" rows={4} maxLength={640} disabled={busy}
              placeholder="Include dates, numbers or anything that could change the interpretation."
              value={draft.body} onChange={e => setDraft({...draft, body:e.target.value})} />
            <Text as="p" variant="body-sm" tone="muted">{draft.body.length} / 640</Text>
          </div>
          <div className="space-y-1">
            <label htmlFor="sf-reference"><Text variant="body-sm" weight="medium">Source or reference</Text></label>
            <Input id="sf-reference" required maxLength={180} disabled={busy} placeholder="Where did this come from?"
              value={draft.source} onChange={e => setDraft({...draft, source:e.target.value})} />
          </div>
          {(error || draft.track !== track) && <div role="alert"><Text tone="danger">{error || 'Waiting for current source access.'}</Text></div>}
        </div>
      </Modal.Body>
      <Modal.Footer>
        <Button type="button" variant="ghost" disabled={busy} onClick={close}>Cancel</Button>
        <Button type="button" variant="primary" loading={busy}
          disabled={busy || draft.track !== track || !draft.title.trim() || !draft.source.trim()}
          onClick={save}>Save evidence</Button>
      </Modal.Footer>
    </Modal>}
  </>;
}
