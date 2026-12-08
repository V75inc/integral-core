import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import type { Entry, EntryTypeNode, OperationalModelFieldSpec, SavedView } from '../../../types';

import { TableWidget } from '../TableWidget';

const slotProps: Array<Record<string, unknown>> = [];

vi.mock('../ComposableViewSlot', () => ({
  ComposableViewSlot: (props: Record<string, unknown>) => {
    slotProps.push(props);
    return (
      <div
        data-testid="composable-view-slot"
        data-view-key={String(props.viewKey ?? '')}
        data-has-entry-types={Array.isArray(props.entryTypes) ? 'yes' : 'no'}
        data-has-fields={Array.isArray(props.fields) ? 'yes' : 'no'}
      />
    );
  },
}));

import { CommandCenterWidget } from '../CommandCenterWidget';

afterEach(() => {
  cleanup();
  slotProps.length = 0;
  vi.clearAllMocks();
});

const noop = () => {};

function commandCenterView(): SavedView {
  return {
    id: 'cc-1',
    name: 'Inventory Command Center',
    type: 'operations-ui/command-center',
    track_id: 'stock-track',
    config: {
      title: 'Inventory Command Center',
      child_views: [{ key: 'stock_table', label: 'Stock' }],
    },
  } as SavedView;
}

describe('CommandCenterWidget child schema forwarding', () => {
  it('forwards entryTypes and fields into each ComposableViewSlot', () => {
    const fields: OperationalModelFieldSpec[] = [
      { key: 'last_movement_at', name: 'Last movement', type: 'datetime' },
    ];
    const entryTypes = [
      {
        id: 'stock_position',
        name: 'Stock position',
        form_schema: { fields },
      },
    ] as EntryTypeNode[];

    render(
      <CommandCenterWidget
        view={commandCenterView()}
        entries={[]}
        isLoading={false}
        onEntryOpen={noop}
        fields={fields}
        entryTypes={entryTypes}
      />
    );

    expect(screen.getByTestId('composable-view-slot')).toHaveAttribute(
      'data-has-entry-types',
      'yes'
    );
    expect(screen.getByTestId('composable-view-slot')).toHaveAttribute(
      'data-has-fields',
      'yes'
    );
    expect(slotProps[0]?.entryTypes).toBe(entryTypes);
    expect(slotProps[0]?.fields).toBe(fields);
    expect(slotProps[0]?.viewKey).toBe('stock_table');
  });
});

describe('Command Center datetime cell formatting', () => {
  it('renders last_movement_at as a compact human datetime, not raw ISO', () => {
    const fields: OperationalModelFieldSpec[] = [
      { key: 'last_movement_at', name: 'Last movement', type: 'datetime' },
    ];
    const entries: Entry[] = [
      {
        id: 'stock-1',
        title: 'Reflective Tape @ Main',
        custom_fields: { last_movement_at: '2026-10-20T10:00:00Z' },
      } as unknown as Entry,
    ];

    render(
      <TableWidget
        view={
          {
            id: 'stock-table',
            name: 'Stock',
            type: 'table',
            track_id: 'stock-track',
            config: {
              columns: [
                { field: 'title', label: 'Position' },
                { field: 'custom_fields.last_movement_at', label: 'Last updated' },
              ],
            },
          } as SavedView
        }
        entries={entries}
        fields={fields}
        isLoading={false}
        onEntryOpen={noop}
      />
    );

    expect(screen.queryByText('2026-10-20T10:00:00Z')).not.toBeInTheDocument();
    expect(screen.getByRole('cell', { name: /20 Oct 2026/ })).toBeInTheDocument();
  });
});
