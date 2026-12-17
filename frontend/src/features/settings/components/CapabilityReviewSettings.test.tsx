import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { CapabilityReviewSettings } from './CapabilityReviewSettings';

const api = vi.hoisted(() => ({
  get: vi.fn(), savePermissions: vi.fn(), staticReadApps: vi.fn(), capabilitySettings: vi.fn(), saveCapabilitySettings: vi.fn(),
}));
vi.mock('../../../api/connectionProfiles', () => ({ connectionProfilesApi: api }));
const page = {
  within_skill: {}, profile_name: 'Enquiries', profile_key: 'public', published_version: 3, app_id: 'app', revision: 10,
  source_fingerprint: 'a'.repeat(64), state: 'unset', activation_supported: false,
  candidates: [
    { key: 'hours', name: 'Hours', type: 'literal', audience: 'hybrid', dependencies: [], mode: 'off', text: 'Weekdays' },
    { key: 'help', name: 'Help', type: 'skill', audience: 'public', dependencies: ['hours'], mode: 'off' },
    { key: 'edit', name: 'Update', type: 'staged', audience: 'public', dependencies: [], mode: 'off' },
  ],
};
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByRole('combobox', { name }), { target: { value } });
const update = vi.fn();
const save = () => screen.getByRole('button', { name: 'Save review rules' });
async function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <CapabilityReviewSettings workspaceId="ws" profileKey="public" revision={10} publishedVersion={3} onUpdate={update} />
  </QueryClientProvider>);
}
beforeEach(() => {
  vi.resetAllMocks();
  api.staticReadApps.mockResolvedValue({ apps: [{ id: 'app', name: 'Signed App' }] });
  api.capabilitySettings.mockResolvedValue(page);
});

it('saves explicit complete choices and prevents the skill from exceeding a dependency', async () => {
  const next = { revision: 11, profiles: { public: { published: { version: 3 } } } };
  api.saveCapabilitySettings.mockResolvedValue(next);
  await mount();
  expect(await screen.findByText('Weekdays')).toBeVisible();
  expect(save()).toBeDisabled();
  expect(within(screen.getByRole('combobox', { name: 'Permission for Update' }))
    .getByRole('option', { name: 'Allow automatically' })).toBeDisabled();
  change('Permission for Help', 'standing');
  expect(save()).toBeDisabled();
  change('Permission for Hours', 'review');
  expect(save()).toBeDisabled();
  change('Permission for Hours', 'standing');
  change('Permission for Update', 'review');
  fireEvent.click(save());
  await waitFor(() => expect(update).toHaveBeenCalledWith(next));
  expect(api.saveCapabilitySettings).toHaveBeenCalledWith('ws', page,
    { hours: 'standing', help: 'standing', edit: 'review' }, {});
});

it('withholds a response from a previous publication', async () => {
  api.capabilitySettings.mockResolvedValue({ ...page, published_version: 2 });
  await mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('Some Apps could not be verified');
  expect(screen.queryByText('Weekdays')).toBeNull();
});

it('shows empty eligibility without offering a save', async () => {
  api.capabilitySettings.mockResolvedValue({ ...page, candidates: [] });
  await mount();
  expect(await screen.findByText(/No eligible tools/)).toBeVisible();
  expect(screen.queryByRole('button', {name:'Save review rules'})).toBeNull();
});

it('does not claim that an unverified save succeeded', async () => {
  api.saveCapabilitySettings.mockRejectedValue(new Error());
  await mount();
  await screen.findByText('Weekdays');
  change('Permission for Hours', 'standing');
  fireEvent.click(save());
  expect(await screen.findByRole('alert')).toHaveTextContent('Save could not be verified');
  expect(update).not.toHaveBeenCalled();
});

it('groups nested dependencies behind an explicit choice and a single save', async () => {
  api.capabilitySettings.mockResolvedValue({ ...page, candidates: [...page.candidates,
    {key:'finish', name:'Finish', type:'skill', audience:'public', dependencies:['help'], mode:'off'}] });
  await mount();
  expect(await screen.findByText(/4 capabilities · Settings only/)).toBeVisible();
  change('Permission for Finish', 'standing');
  expect(save()).toBeDisabled();
  expect(screen.getByText(/Help, Hours → Allow automatically/)).toBeVisible();
  fireEvent.click(screen.getByRole('button', {name:'Apply requirements for Finish'}));
  expect(save()).toBeEnabled();
  expect(screen.getByLabelText('Permission for Help')).toHaveValue('standing');
  expect(screen.getByLabelText('Permission for Hours')).toHaveValue('standing');
  expect(screen.getByLabelText('Permission for Update')).toHaveValue('off');
  expect(screen.getByLabelText('Scope for Hours')).toHaveValue('help');
  expect(screen.getByLabelText('Scope for Help')).toHaveValue('finish');
  expect(api.saveCapabilitySettings).not.toHaveBeenCalled();
  change('Permission for Finish', 'off');
  expect(screen.getByLabelText('Permission for Help')).toHaveValue('off');
  expect(screen.getByLabelText('Permission for Hours')).toHaveValue('off');
  change('Permission for Hours', 'review');
  fireEvent.click(screen.getByRole('button', {name:'Set all to Off'}));
  expect(screen.getByLabelText('Permission for Finish')).toHaveValue('off');
  expect(save()).toBeDisabled();
});

it('cannot bulk-enable a staged action through a skill', async () => {
  api.capabilitySettings.mockResolvedValue({ ...page, candidates: [...page.candidates,
    {key:'finish', name:'Finish', type:'skill', audience:'public', dependencies:['edit'], mode:'off'}] });
  await mount();
  await screen.findByText('Weekdays');
  change('Permission for Finish', 'standing');
  expect(screen.queryByRole('button', {name:'Apply requirements for Finish'})).toBeNull();
  expect(save()).toBeDisabled();
  change('Permission for Finish', 'review');
  fireEvent.click(screen.getByRole('button', {name:'Apply requirements for Finish'}));
  expect(screen.getByLabelText('Permission for Update')).toHaveValue('review');
  expect(save()).toBeEnabled();
});

it('groups eligible declarations across installed Apps and pages without selecting an App', async () => {
  api.staticReadApps.mockResolvedValueOnce({apps:[{id:'app',name:'Signed App'}],next_cursor:'next'})
    .mockResolvedValueOnce({apps:[{id:'app',name:'Signed App'},{id:'second',name:'Second App'}]});
  api.capabilitySettings.mockImplementation(async (_,__,___,id) =>
    ({...page,app_id:id,candidates:page.candidates.slice(0,2)}));
  await mount();
  expect(await screen.findByText('Installed apps (2)')).toBeVisible();
  expect(api.capabilitySettings).toHaveBeenCalledTimes(2);
  const search = screen.getByRole('searchbox');
  fireEvent.change(search, {target:{value:'second'}});
  expect(screen.queryByRole('region', {name:'Signed App'})).toBeNull();
  expect(screen.getByRole('region', {name:'Second App'})).toBeVisible();
  fireEvent.change(search, {target:{value:''}});
  expect(screen.getByText('Signed App').closest('details')).not.toHaveAttribute('open');
  fireEvent.click(screen.getByText('Signed App'));
  expect(screen.getByText('Signed App').closest('details')).toHaveAttribute('open');
  expect(screen.getByText('Second App').closest('details')).not.toHaveAttribute('open');
  fireEvent.click(screen.getByText('Second App'));
  for (const name of ['Signed App', 'Second App']) {
    const group = within(screen.getByRole('region', {name}));
    expect(group.getByLabelText('Permission for Help')).toBeEnabled();
    expect(group.getByLabelText('Permission for Hours')).toBeEnabled();
  }
  expect(api.saveCapabilitySettings).not.toHaveBeenCalled();
});

it.each(['internal',undefined])('withholds invalid public catalogue responses (%s)', async audience => {
  api.capabilitySettings.mockResolvedValue({...page,candidates:[{...page.candidates[0],audience}]});
  await mount();
  expect(await screen.findByRole('alert')).toHaveTextContent('Some Apps could not be verified');
  expect(screen.queryByText('Weekdays')).toBeNull();
});

it('saves two changed installations together and verifies the returned publication', async () => {
  api.staticReadApps.mockResolvedValue({apps: [{id:'first',name:'First'}, {id:'second',name:'Second'}]});
  api.capabilitySettings.mockImplementation(async (_ws, _rev, _key, id) => ({
    ...page, app_id: id, private_permissions: true, permission_status: 'unissued',
    candidates: [{...page.candidates[0], name: id + ' info'}, page.candidates[1]],
  }));
  api.savePermissions.mockResolvedValue({revision:12,scope:'private_profile',live_activation_supported:false});
  const next = {revision:12,profiles:{public:{published:{version:3}}}};
  api.get.mockResolvedValue(next);
  await mount();
  fireEvent.click(await screen.findByText('First'));
  change('Permission for first info', 'standing');
  fireEvent.click(screen.getByText('Second'));
  change('Permission for second info', 'review');
  fireEvent.click(screen.getByRole('button', {name:'Save permissions'}));
  await waitFor(() => expect(update).toHaveBeenCalledWith(next));
  expect(api.savePermissions).toHaveBeenCalledTimes(1);
  expect(api.savePermissions).toHaveBeenCalledWith('ws', 'public', 10, expect.any(String), [
    {app_id:'first',source_fingerprint:page.source_fingerprint,modes:{hours:'standing',help:'off'},within_skill:{}},
    {app_id:'second',source_fingerprint:page.source_fingerprint,modes:{hours:'review',help:'off'},within_skill:{}},
  ]);
  expect(api.saveCapabilitySettings).not.toHaveBeenCalled();
});

it('withholds automatic activation of review-only choices and never upgrades old choices implicitly', async () => {
  api.capabilitySettings.mockResolvedValue({...page, state:'saved', private_permissions:true, permission_status:'unissued'});
  await mount();
  expect(await screen.findByText(/Previous choices are review only/)).toBeVisible();
  expect(within(screen.getByRole('combobox', {name:'Permission for Help'}))
    .getByRole('option', {name:'Allow automatically'})).toBeDisabled();
  expect(screen.queryByRole('button',{name:'Save permissions'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'Include reviewed settings'}));
  expect(screen.getByRole('button',{name:'Save permissions'})).toBeEnabled();
  fireEvent.click(screen.getByRole('button',{name:'Reset edits'}));
  expect(screen.queryByRole('button',{name:'Save permissions'})).toBeNull();
  expect(api.savePermissions).not.toHaveBeenCalled();
});

it('keeps edits visible when the server refuses delegation', async () => {
  api.capabilitySettings.mockResolvedValue({...page, private_permissions:true,permission_status:'unissued'});
  api.savePermissions.mockRejectedValue({response:{status:403,data:{message:'Action exceeds current delegator authority'}}});
  await mount();
  await screen.findByText('Weekdays');
  change('Permission for Hours', 'standing');
  fireEvent.click(screen.getByRole('button',{name:'Save permissions'}));
  expect(await screen.findByText('Action exceeds current delegator authority')).toBeVisible();
  expect(screen.getByRole('combobox',{name:'Permission for Hours'})).toHaveValue('standing');
  expect(update).not.toHaveBeenCalled();
  expect(api.saveCapabilitySettings).not.toHaveBeenCalled();
});

it('saves a generic skill-scoped action for connected execution', async () => {
  api.capabilitySettings.mockResolvedValue({...page, private_permissions: true, candidates: [
    {...page.candidates[0], type: 'direct', name: 'Change reservation', origin: 'registered'},
    {...page.candidates[1], origin: 'registered'},
  ]});
  const next = {revision: 11, profiles: {public: {published: {version: 3}}}};
  api.savePermissions.mockResolvedValue({revision: 11, scope: 'profile_operations', live_activation_supported: true});
  api.get.mockResolvedValue(next);
  await mount();
  await screen.findByRole('combobox', {name: 'Permission for Change reservation'});
  change('Permission for Change reservation', 'standing');
  change('Permission for Help', 'standing');
  change('Scope for Change reservation', 'help');
  fireEvent.click(screen.getByRole('button', {name: 'Save permissions'}));
  await waitFor(() => expect(update).toHaveBeenCalledWith(next));
});
