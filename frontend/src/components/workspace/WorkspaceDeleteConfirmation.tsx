import { useRef, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { Button, LINE_ICON_STROKE, Modal } from '../ui';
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
  const confirmationRef = useRef<HTMLInputElement>(null);
  return (
    <Modal open
      title="Confirm workspace deletion"
      titleIcon={<Trash2 size={15} strokeWidth={LINE_ICON_STROKE} />}
      variant="compact" width="max-w-dialog-confirm"
      onClose={() => { if (!deleting) onCancel(); }}
      disableEscape={deleting}
      initialFocusRef={confirmationRef}>
      <div className="space-y-4 p-4">
        <Text as="p" tone="muted">
          This permanently removes <strong className="font-medium">{workspaceName}</strong>, its settings and workspace chat history. This cannot be undone.
        </Text>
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
            ref={confirmationRef}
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
    </Modal>
  );
}
