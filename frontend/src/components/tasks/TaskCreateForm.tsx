import { useEffect, useId, useRef, useState, type FormEvent } from 'react';
import { tasksApi, type TaskDestination } from '../../api/tasks';
import { errorMessageFromAxios } from '../../api/helpers';
import { Input, Select, Surface, Text, Textarea } from '../../ui';
import { Button } from '../ui';

export function TaskCreateForm({ workspaceId, onCreated, onCancel }: {
  workspaceId: string;
  onCreated: () => void;
  onCancel: () => void;
}) {
  const id = useId();
  const [destinations, setDestinations] = useState<TaskDestination[]>([]);
  const [truncated, setTruncated] = useState(false);
  const [destination, setDestination] = useState('');
  const [outcome, setOutcome] = useState('');
  const [date, setDate] = useState('');
  const [notes, setNotes] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const savingRef = useRef(false);
  const pending = useRef<AbortController | null>(null);
  const selected = destinations.find(row => row.entry_type_id === destination);

  useEffect(() => {
    const controller = new AbortController();
    tasksApi.destinations(workspaceId, controller.signal).then(result => {
      if (controller.signal.aborted) return;
      if (result.workspace_id !== workspaceId) throw new Error('Destination scope changed');
      setDestinations(result.items);
      setTruncated(result.truncated);
      if (result.items.length === 1) setDestination(result.items[0].entry_type_id);
    }).catch(err => {
      if (!controller.signal.aborted) setError(errorMessageFromAxios(err, 'Could not load task destinations.'));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => { controller.abort(); pending.current?.abort(); };
  }, [workspaceId]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!selected || !outcome.trim() || savingRef.current) return;
    savingRef.current = true;
    setSaving(true);
    setError('');
    const controller = new AbortController();
    pending.current = controller;
    try {
      await tasksApi.create(workspaceId, {
        track_id: selected.track_id, entry_type_id: selected.entry_type_id,
        outcome: outcome.trim(),
        ...(date ? { due_date: date } : {}),
        ...(notes.trim() ? { notes: notes.trim() } : {}),
      }, controller.signal);
      if (!controller.signal.aborted) onCreated();
    } catch (err) {
      if (!controller.signal.aborted) {
        setError(errorMessageFromAxios(err, 'Could not confirm task creation. Refresh the task list before retrying.'));
      }
    } finally {
      if (!controller.signal.aborted) {
        savingRef.current = false;
        setSaving(false);
      }
    }
  }

  return (
    <Surface as="section" aria-label="New task form" tone="panel" border="subtle" radius="card" padding="md">
      <form onSubmit={submit} className="space-y-3">
        <Text as="h3" variant="heading-sm">New task</Text>
        <Text as="p" variant="meta" tone="muted">Record your task for tracking only. This does not assign or execute work.</Text>
        {loading && <Text as="p" role="status" tone="muted">Loading task destinations…</Text>}
        {!loading && !destinations.length && <Text as="p" tone="muted">No writable published task types are available. Set up a task type in an existing Track before recording tasks.</Text>}
        {truncated && <Text as="p" tone="muted">More destinations may exist; use the ordinary Track editor for those not shown.</Text>}
        {destinations.length > 0 && <>
          <div className="space-y-1">
            <Text as="label" variant="label" htmlFor={id + '-destination'}>Destination</Text>
            <Select id={id + '-destination'} required disabled={saving} value={destination} onChange={e => setDestination(e.target.value)}>
              <option value="">Choose a task type</option>
              {destinations.map(row => <option key={row.entry_type_id} value={row.entry_type_id}>{row.track_title} / {row.entry_type_name}</option>)}
            </Select>
            {selected?.initial_status && <Text as="p" variant="meta" tone="muted">Initial tracking state: {selected.initial_status === 'proposed' ? 'Proposed' : 'Open'}. No assignment is created.</Text>}
          </div>
          <div className="space-y-1">
            <Text as="label" variant="label" htmlFor={id + '-outcome'}>Requested outcome</Text>
            <Textarea id={id + '-outcome'} value={outcome} onChange={e => setOutcome(e.target.value)} required maxLength={selected?.outcome_max_length ?? 2000} disabled={saving} rows={2} />
          </div>
          <div className="space-y-1">
            <Text as="label" variant="label" htmlFor={id + '-date'}>Requested deadline (optional)</Text>
            <Input id={id + '-date'} type="date" value={date} disabled={saving} onChange={e => setDate(e.target.value)} />
            {selected && !selected.due_date_mapped && <Text as="p" variant="meta" tone="muted">This type has no declared deadline field. The requested date will be kept in the task notes.</Text>}
          </div>
          <div className="space-y-1">
            <Text as="label" variant="label" htmlFor={id + '-notes'}>Context and uncertainties (optional)</Text>
            <Textarea id={id + '-notes'} value={notes} onChange={e => setNotes(e.target.value)} maxLength={2000} disabled={saving} rows={3} />
          </div>
        </>}
        {error && <Text as="p" role="alert" tone="danger">{error}</Text>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" loading={saving} disabled={!selected || !outcome.trim() || outcome.length > (selected?.outcome_max_length ?? 0)}>Record task</Button>
          <Button type="button" variant="secondary" disabled={saving} onClick={onCancel}>Cancel</Button>
        </div>
      </form>
    </Surface>
  );
}
