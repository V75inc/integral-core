import type { ReactNode } from "react";
import { Surface, Text } from "../../../ui";
import { useVoiceSession } from "../nativeVoiceSession";

export function ThreadEmptyState({ threadId, workspaceId, children }: {
  threadId?: string | null;
  workspaceId?: string | null;
  children: ReactNode;
}) {
  const call = useVoiceSession();
  if (!threadId || !call?.ready || call.threadId !== threadId || call.workspaceId !== workspaceId) {
    return <>{children}</>;
  }
  return (
    <div className="my-auto flex justify-center">
      <Surface tone="panel" border="subtle" radius="pill" padding="none" className="inline-flex items-center gap-2 px-3 py-1.5">
        <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-[var(--success-fg)] motion-safe:animate-pulse" />
        <Text as="span" variant="body-sm" tone="muted">Voice call in progress</Text>
      </Surface>
    </div>
  );
}
