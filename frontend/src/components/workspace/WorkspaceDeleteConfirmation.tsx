import { useState } from 'react';
import { Trash2 } from 'lucide-react';
import { Button, LINE_ICON_STROKE } from '../ui';
import { Input, Text } from '../../ui';

interface Props {
  workspaceName: string;
  hasKnownContents: boolean;
  deleting: boolean;
  error: string | null;
  onCancel: () => void;
  onConfirm: (cascade: boolean) => void;
}

/** The server independently checks all contents, including resources omitted
 * from the visible list. Never default to, infer, or retry with cascade. */
export function WorkspaceDeleteConfirmation({
  workspaceName,
  hasKnownContents,
  deleting,
  error,
  onCancel,
  onConfirm,
}: Props) {
  const [confirmation, setConfirmation] = useState('');
  const [cascade, setCascade] = useState(false);
  const canSubmit = !deleting && confirmation === workspaceName && (!hasKnownContents || cascade);
  return (
    <div
      className="fixed inset-0 z-overlay flex items-center justify-center bg-black/40 backdrop-blur-sm p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Confirm workspace deletion"
      onClick={e => { if (e.target === e.currentTarget && !deleting) onCancel(); }}
    >
      <div className="bg-[var(--surface)] rounded-[var(--radius-dialog,12px)] shadow-2xl w-full max-w-md p-6 space-y-4">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--danger-bg,#fef2f2)]">
            <Trash2 size={15} className="text-[var(--danger-fg,#b91c1c)]" strokeWidth={LINE_ICON_STROKE} />
          </span>
          <div>
            <Text variant="heading-md" weight="semibold" as="h2">Delete workspace?</Text>
            <Text as="p" tone="muted" className="mt-1">
              This permanently removes <strong className="font-medium">{workspaceName}</strong>, its settings and workspace chat history. This cannot be undone.
            </Text>
          </div>
        </div>
        {hasKnownContents && (
          <Text as="p">
            This workspace contains apps or tracks. To keep its contents, cancel and arrange a reviewed move to another workspace before deleting.
          </Text>
        )}
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            checked={cascade}
            disabled={deleting}
            onChange={e => setCascade(e.target.checked)}
            className="mt-1"
          />
          <Text>Permanently delete all contents too, including apps, tracks and entries.</Text>
        </label>
        <div>
          <Text as="label" variant="label" tone="subtle" htmlFor="ws-delete-confirm" className="block mb-1.5">
            Type <Text as="strong" variant="label" tone="default">{workspaceName}</Text> to confirm
          </Text>
          <Input
            id="ws-delete-confirm"
            type="text"
            className="w-full"
            value={confirmation}
            onChange={e => setConfirmation(e.target.value)}
            disabled={deleting}
            placeholder={workspaceName}
            autoFocus
          />
        </div>
        {error && <Text as="p" variant="body-sm" tone="danger" role="alert">{error}</Text>}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" size="sm" onClick={onCancel} disabled={deleting}>Cancel</Button>
          <Button
            variant="danger"
            size="sm"
            onClick={() => { if (canSubmit) onConfirm(cascade); }}
            disabled={!canSubmit}
          >
            {deleting ? 'Deleting…' : cascade ? 'Delete workspace and contents' : 'Delete workspace'}
          </Button>
        </div>
      </div>
    </div>
  );
}
