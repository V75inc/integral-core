import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { OperationalModelFieldSpec, SavedView } from '../../../types';
import { CommandCenterWidget } from '../CommandCenterWidget';

vi.mock('../ComposableViewSlot', () => ({ ComposableViewSlot: ({ fields, entryTypes }: { fields?: OperationalModelFieldSpec[]; entryTypes?: { id: string }[] }) => (
  <div data-testid="child-schema">{fields?.map(field => `${field.key}:${field.type}`).join(',')}|{entryTypes?.map(type => type.id).join(',')}</div>
) }));

describe('CommandCenterWidget child schema', () => {
  it('forwards relation and date types to embedded tables', () => {
    const fields = [{ key: 'client', name: 'Client', type: 'relation', relation: { target: 'entry', many: false } }, { key: 'received', name: 'Received', type: 'date' }] as OperationalModelFieldSpec[];
    render(<CommandCenterWidget view={{ id: 'v', track_id: 't', name: 'Dashboard', type: 'operations-ui/command-center', config: { child_views: ['inbox'] } } as SavedView} entries={[]} fields={fields} entryTypes={[{ id: 'et', name: 'Request' }]} isLoading={false} onEntryOpen={() => {}} />);
    expect(screen.getByTestId('child-schema').textContent).toBe('client:relation,received:date|et');
  });
});
