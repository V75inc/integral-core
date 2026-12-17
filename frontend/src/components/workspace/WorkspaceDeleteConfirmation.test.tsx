import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useState } from 'react';
import { WorkspaceDeleteConfirmation } from './WorkspaceDeleteConfirmation';

afterEach(cleanup);
function setup(hasKnownContents = false, error: string | null = null) {
  const onConfirm = vi.fn();
  const onCancel = vi.fn();
  render(<WorkspaceDeleteConfirmation workspaceName="Sample workspace" hasKnownContents={hasKnownContents}
    deleting={false} error={error} onCancel={onCancel} onConfirm={onConfirm} />);
  return { onConfirm, onCancel };
}
function confirmName() {
  fireEvent.change(screen.getByLabelText(/Type Sample workspace to confirm/), { target: { value: 'Sample workspace' } });
}
describe('Workspace deletion confirmation', () => {
  it('initially focuses the typed confirmation and Escape restores the launcher', async () => {
    function Harness() {
      const [open, setOpen] = useState(false);
      return <><button onClick={() => setOpen(true)}>Open deletion prompt</button>
        {open && <WorkspaceDeleteConfirmation workspaceName="Sample workspace" hasKnownContents={false}
          deleting={false} error={null} onCancel={() => setOpen(false)} onConfirm={vi.fn()} />}</>;
    }
    render(<Harness />);
    const launcher = screen.getByRole('button', { name: 'Open deletion prompt' });
    launcher.focus();
    fireEvent.click(launcher);
    await waitFor(() => expect(screen.getByLabelText(/Type Sample workspace to confirm/)).toHaveFocus());
    fireEvent.keyDown(window, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(launcher).toHaveFocus();
  });

  it('only sends empty-only deletion by default and requires the exact name', () => {
    const { onConfirm } = setup();
    expect(screen.getByRole('button', { name: 'Delete workspace' })).toBeDisabled();
    confirmName();
    fireEvent.click(screen.getByRole('button', { name: 'Delete workspace' }));
    expect(onConfirm).toHaveBeenCalledExactlyOnceWith(false);
  });
  it('requires explicit cascade consent for known contents and never defaults to it', () => {
    const { onConfirm } = setup(true);
    confirmName();
    expect(screen.getByRole('button', { name: 'Delete workspace' })).toBeDisabled();
    expect(screen.getByRole('checkbox')).not.toBeChecked();
    expect(screen.getByText(/To keep its contents, cancel/)).toBeVisible();
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(screen.getByRole('button', { name: 'Delete workspace and contents' }));
    expect(onConfirm).toHaveBeenCalledExactlyOnceWith(true);
  });
  it('retains non-cascade consent when the server rejects undisplayed contents', () => {
    const { onConfirm, onCancel } = setup(false, 'Nonempty workspace requires explicit destination rehome or cascade deletion');
    confirmName();
    expect(screen.getByRole('alert')).toHaveTextContent(/Nonempty workspace/);
    expect(screen.getByRole('checkbox')).not.toBeChecked();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(onCancel).toHaveBeenCalledOnce();
    expect(onConfirm).not.toHaveBeenCalled();
  });
});
