import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import '@testing-library/jest-dom/vitest';
import type { Entry, EntryTypeNode, SavedView } from '../../../types';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import apiClient from '../../../api/client';

const mockTracksList = vi.fn();
const mockEntriesList = vi.fn();
const mockEntryTypesList = vi.fn();

vi.mock('../../../api', async importOriginal => {
  const actual = await importOriginal<typeof import('../../../api')>();
  return {
    ...actual,
    tracksApi: { ...actual.tracksApi, list: (...args: unknown[]) => mockTracksList(...args) },
    entriesApi: { ...actual.entriesApi, list: (...args: unknown[]) => mockEntriesList(...args) },
    entryTypesApi: { ...actual.entryTypesApi, list: (...args: unknown[]) => mockEntryTypesList(...args) },
  };
});

import { ReportCenterWidget } from '../ReportCenterWidget';

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.restoreAllMocks();
});

function view(config: Record<string, unknown>): SavedView {
  return {
    id: 'view-1',
    name: 'Payroll Reports & Trends',
    type: 'operations-ui/report-center',
    track_id: 'payroll_reports',
    config,
  } as SavedView;
}

const noop = () => {};

describe('ReportCenterWidget with source_track', () => {
  it("humanizes a select column's value even though the CURRENT track (a dashboard-only track with no entry types of its own) carries no field metadata — must resolve the sourced track's own fields", async () => {
    // Real-world shape: payroll-app's "Payroll Reports & Trends" track
    // declares zero entry_types (it's a dashboard-only track) and reports
    // via `source_track: pay_runs`. Its own `fields` prop (from the
    // CURRENT track) is empty, but the sourced pay_run entries have a
    // `status` select field — the table column must still humanize
    // "approved" the same way TableWidget's Pay Runs tab already does,
    // not print the raw stored value.
    mockTracksList.mockResolvedValue([
      { id: 'trk_pay_runs', title: 'Guyana Pay Runs', template_id: 'pay_runs' },
    ]);
    mockEntriesList.mockResolvedValue([
      {
        id: 'e1',
        title: 'September 2026',
        status: 'active',
        custom_fields: { status: 'approved', pay_date: '2026-10-05' },
      },
    ] as unknown as Entry[]);
    mockEntryTypesList.mockResolvedValue([
      {
        id: 'et1',
        name: 'Pay run',
        form_schema: {
          fields: [{ key: 'status', name: 'Status', type: 'select', enum: ['draft', 'approved', 'paid'] }],
        },
      },
    ] as unknown as EntryTypeNode[]);

    render(
      <ReportCenterWidget
        view={view({
          title: 'Payroll Reports & Trends',
          source_track: 'pay_runs',
          reports: [
            {
              key: 'pay_run_register',
              kind: 'table',
              title: 'Pay-run register',
              columns: [
                { label: 'Pay run', field: 'title' },
                { label: 'Status', field: 'custom_fields.status' },
                { label: 'Lifecycle', field: 'status' },
              ],
            },
          ],
        })}
        entries={[]}
        fields={[]}
        isLoading={false}
        onEntryOpen={noop}
      />
    );

    await waitFor(() => {
      expect(mockEntryTypesList).toHaveBeenCalledWith({ track_id: 'trk_pay_runs' });
    });
    await waitFor(() => {
      expect(screen.getAllByText('Approved').length).toBeGreaterThan(0);
    });
    expect(screen.queryByText('approved')).not.toBeInTheDocument();
    expect(screen.getAllByText('active').length).toBeGreaterThan(0);
  });
  it('renders a sourced relation label and timezone-stable date rather than raw stored values', async () => {
    mockTracksList.mockResolvedValue([{ id: 'trk_requests', title: 'Requests', template_id: 'requests' }]);
    mockEntriesList.mockResolvedValue([{
      id: 'e1', title: 'Synthetic request',
      custom_fields: { supplier: 'supplier-1', received: '2026-10-05' },
    }] as unknown as Entry[]);
    mockEntryTypesList.mockResolvedValue([{
      id: 'et1', name: 'Request', form_schema: { fields: [
        { key: 'supplier', name: 'Supplier', type: 'relation',
          relation: { target: 'entry', target_entry_types: ['supplier'], many: false } },
        { key: 'received', name: 'Received', type: 'date' },
      ] }
    }] as unknown as EntryTypeNode[]);
    const lookup = vi.spyOn(apiClient, 'post').mockResolvedValue({
      data: { targets: [{ id: 'supplier-1', title: 'Example Supplier', track_id: 'trk_suppliers' }] },
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter>
      <ReportCenterWidget view={view({ source_track: 'requests', reports: [
        { key: 'requests', kind: 'table', title: 'Request register', columns: [
          { label: 'Supplier', field: 'custom_fields.supplier' },
          { label: 'Received', field: 'custom_fields.received' },
        ] }
      ] })} entries={[]} fields={[]} isLoading={false} onEntryOpen={noop} />
    </MemoryRouter></QueryClientProvider>);
    expect(await screen.findByText('Example Supplier')).toBeInTheDocument();
    expect(screen.getByText('05 Oct 2026')).toBeInTheDocument();
    expect(screen.queryByText('supplier-1')).not.toBeInTheDocument();
    expect(screen.queryByText('2026-10-05')).not.toBeInTheDocument();
    expect(lookup).toHaveBeenCalled();
  });

});
