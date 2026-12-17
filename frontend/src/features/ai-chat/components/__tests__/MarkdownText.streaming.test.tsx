import { useMemo } from 'react';
import { render, screen, waitFor } from '@testing-library/react';
import {
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
  useExternalStoreRuntime,
  type ThreadMessageLike,
} from '@assistant-ui/react';
import { describe, expect, it } from 'vitest';
import { MemoryRouter } from 'react-router-dom';
import { MarkdownText } from '../MarkdownText';

const identity = (message: ThreadMessageLike) => message;
const onNew = async () => {};
const Message = () => <MessagePrimitive.Parts components={{ Text: MarkdownText }} />;

function Harness({ text, running }: { text: string; running: boolean }) {
  const messages = useMemo<ThreadMessageLike[]>(() => [{
    id: 'answer', role: 'assistant', content: [{ type: 'text', text }],
    status: running ? { type: 'running' } : { type: 'complete', reason: 'stop' },
  }], [text, running]);
  const store = useMemo(() => ({
    messages, isRunning: running, onNew, convertMessage: identity,
  }), [messages, running]);
  const runtime = useExternalStoreRuntime(store);
  return <AssistantRuntimeProvider runtime={runtime}>
    <ThreadPrimitive.Messages components={{ Message }} />
  </AssistantRuntimeProvider>;
}

describe('real streamed markdown', () => {
  it('publishes the entire fenced quote when a streamed answer settles', async () => {
    const { container, rerender } = render(<Harness text={'Before\n\n```text\nSy'} running />);
    // Live interpolation may retain a prefix until the next chunk. Verify
    // settlement, rather than requiring an exact animation frame under load.
    await waitFor(() => expect(container.querySelector('code')).toHaveTextContent('S'));
    const complete = 'Before\n\n```text\nSynthetic approval test\n```\n\nAfter';
    rerender(<Harness text={complete} running />);
    rerender(<Harness text={complete} running={false} />);
    await waitFor(() => expect(screen.getByText('After')).toBeVisible());
    await waitFor(() => expect(container.querySelector('code')).toHaveTextContent('Synthetic approval test'));
  });

  it('renders separate canonical candidates and historical conversation citations on settlement', async () => {
    const report = '## Current workspace evidence\n- [Candidate 1: Mira Sol](/entries/n.Entry.person-a)\n- [Candidate 2: Mira Sol](/entries/n.Entry.person-b)\n\n## Historical conversation statements\n- [2026-12-04 conversation](/agent?thread=n.ChatThread.promise)';
    const { rerender } = render(<MemoryRouter><Harness text={report} running /></MemoryRouter>);
    rerender(<MemoryRouter><Harness text={report} running={false} /></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole('link', { name: 'Candidate 1: Mira Sol' })).toHaveAttribute('href', '/entries/n.Entry.person-a'));
    expect(screen.getByRole('link', { name: 'Candidate 2: Mira Sol' })).toHaveAttribute('href', '/entries/n.Entry.person-b');
    expect(screen.getByRole('link', { name: '2026-12-04 conversation' })).toHaveAttribute('href', '/agent?thread=n.ChatThread.promise');
  });

});
