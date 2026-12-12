import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { PrivateStaticReadPreview } from './PrivateStaticReadPreview';

const mocks = vi.hoisted(() => ({
  staticReadApps: vi.fn(), staticReadCandidates: vi.fn(),
  reviewStaticReads: vi.fn(), runStaticReads: vi.fn(),
}));
vi.mock('../../../api/connectionProfiles', () => ({ connectionProfilesApi: mocks }));

const setup = {
  workspaceId: 'ws', profileKey: 'public', revision: 10, publishedVersion: 3,
};
const candidate = { key: 'hours', name: 'Hours', description: 'Fixed App hours', audience: 'public' };
const candidatePage = {
  state: 'candidates', preview_only: true, live_activation_supported: false,
  profile_key: 'public', app_id: 'app', revision: 10, published_version: 3,
  candidates: [candidate, { key: 'faq', name: 'FAQ', description: 'Fixed info', audience: 'hybrid' }],
};
const fingerprint = 'a'.repeat(64);
const review = {
  state: 'review_required', preview_only: true, live_activation_supported: false,
  profile_key: 'public', app_id: 'app', revision: 10, review_fingerprint: fingerprint,
  selected_reads: [{ ...candidate, text: 'Open weekdays', kind: 'read' }],
};
const result = {
  state: 'preview_complete', preview_only: true, live_activation_supported: false,
  outputs: { hours: { text: 'Open weekdays' } },
};
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><PrivateStaticReadPreview {...setup} /></QueryClientProvider>);
}
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }));
async function chooseApp() {
  click('Browse private App information');
  const select = await screen.findByRole('combobox', { name: 'App for private preview' });
  fireEvent.change(select, { target: { value: 'app' } });
}
beforeEach(() => {
  vi.resetAllMocks();
  mocks.staticReadApps.mockResolvedValue({ apps: [{ id: 'app', name: 'Synthetic App' }] });
  mocks.staticReadCandidates.mockResolvedValue(candidatePage);
  mocks.reviewStaticReads.mockResolvedValue(review);
  mocks.runStaticReads.mockResolvedValue(result);
});
it('lists metadata only, requires exact owner review and a second separate private preview action', async () => {
  mount();
  expect(mocks.staticReadApps).not.toHaveBeenCalled();
  await chooseApp();
  const hours = await screen.findByRole('checkbox', { name: 'Hours' });
  expect(screen.getByRole('checkbox', { name: 'FAQ' })).toBeVisible();
  expect(screen.queryByText('Open weekdays')).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Review selected literal text' })).toBeDisabled();
  fireEvent.click(hours);
  click('Review selected literal text');
  expect(await screen.findByText('Open weekdays')).toBeVisible();
  expect(mocks.reviewStaticReads).toHaveBeenCalledWith('ws', 10, 'public', 'app', ['hours'], expect.any(AbortSignal));
  expect(mocks.runStaticReads).not.toHaveBeenCalled();
  click('Run private preview');
  expect(await screen.findByText(/Private preview complete — no live capability enabled/)).toBeVisible();
  expect(mocks.runStaticReads).toHaveBeenCalledWith('ws', 10, 'public', 'app', ['hours'], fingerprint, expect.any(AbortSignal));
  fireEvent.click(screen.getByRole('checkbox', { name: 'FAQ' }));
  expect(screen.queryByRole('button', { name: 'Run private preview' })).not.toBeInTheDocument();
});
it('withholds a mismatched or nonpublic candidate response', async () => {
  mocks.staticReadCandidates.mockResolvedValue({
    ...candidatePage, candidates: [{ ...candidate, audience: 'internal' }],
  });
  mount(); await chooseApp();
  expect(await screen.findByRole('alert')).toHaveTextContent('No private preview candidates');
  expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
  expect(mocks.reviewStaticReads).not.toHaveBeenCalled();
});
it('does not expose a review result if current backend review cannot be established', async () => {
  mocks.reviewStaticReads.mockRejectedValue(new Error('stale'));
  mount(); await chooseApp();
  fireEvent.click(await screen.findByRole('checkbox', { name: 'Hours' }));
  click('Review selected literal text');
  expect(await screen.findByRole('alert')).toHaveTextContent('Private review is unavailable');
  expect(screen.queryByRole('button', { name: 'Run private preview' })).not.toBeInTheDocument();
  await waitFor(() => expect(mocks.runStaticReads).not.toHaveBeenCalled());
});
