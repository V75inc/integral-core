import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { EntryProjectionContext, type EntryProjection } from './entryProjection';
import EntryInsights from './EntryInsights';
import { clearEntryStop, entryStop } from './fieldJourney';
import { pairKey } from './fieldHome';
import type { Suggestion } from './Synergy';

const { get, list } = vi.hoisted(() => ({ get: vi.fn(), list: vi.fn() }));
vi.mock('../../api/client', () => ({ default: {get} }));
vi.mock('../../api', () => ({appsApi:{list}}));
const source = { workspace:'w', viewer:'me', entry:'e', track:'t' };
const one: Suggestion = {
  request:'/tracks/t?entry=e', offer:'/tracks/g?entry=f', purpose:'discover.v1',
  why:'Synergy AI · A delayed release.', evidence:['East depot','Gate log'],
  uncertainty:'whether the clocks agree', resource:'Timing', action:'none', requested:null, available:null,
  goalIndex:0, outcomeId:'dispatch', requestTitle:'Report', offerTitle:'Scanner',
};
const two: Suggestion = {
  ...one, request:one.offer, offer:one.request, why:'Two vehicles.', goalIndex:1, outcomeId:'trace',
  requestTitle:one.offerTitle, offerTitle:one.requestTitle, evidence:['Scan two','Truck'],
};
const goal = {path:'/tracks/outcomes',title:'Main', outcomes:['Reduce delays','Trace departures'], outcomeIds:['dispatch','trace']};
const data = { enabled:true, goal, proposal:one, others:[two] };
const feed = {workspace:'w',viewer:'me',app:'app',data};
function Location() {
  const loc = useLocation();
  return <output>{loc.pathname + loc.search + JSON.stringify(loc.state)}</output>;
}
function shared(input: EntryProjection = feed) {
  return <MemoryRouter initialEntries={[{pathname:'/feed',key:'origin'}]}>
    <EntryProjectionContext.Provider value={input}><EntryInsights {...source}/></EntryProjectionContext.Provider>
    <Location/>
  </MemoryRouter>;
}
afterEach(() => {
  cleanup();
  clearEntryStop('origin');
  vi.resetAllMocks();
  vi.useRealTimers();
});

it('reuses the live Feed, joins either source exactly and preserves parallel Outcomes across replay', () => {
  const {rerender} = render(shared({...feed, data:{...data, others:[one,two,two]}}));
  expect(screen.getByText('1 of 2')).toBeVisible();
  expect(screen.getByText('Synergy').querySelector('.lucide-target')).toHaveAttribute('aria-hidden','true');
  expect(screen.getByText('A delayed release.')).toBeVisible();
  expect(screen.queryByText('Gate log')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:/View evidence/}));
  expect(screen.getByText(/clocks agree/)).toBeVisible();
  expect(screen.getByRole('link',{name:'Scanner'})).toHaveAttribute('href',one.offer);
  fireEvent.click(screen.getByLabelText('Previous insight'));
  expect(screen.getByText('2 of 2')).toBeVisible();
  expect(screen.queryByText(/clocks agree/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:/View evidence/}));
  expect(screen.getByText(/Trace departures/)).toBeVisible();
  expect(screen.getByText(/“Truck”/)).toBeVisible();
  rerender(shared({...feed, data:{...data,proposal:two,others:[one]}}));
  expect(screen.getByText('1 of 2')).toBeVisible();
  expect(screen.getByText('Two vehicles.')).toBeVisible();
  fireEvent.click(screen.getByRole('link',{name:'Explore in Field'}));
  expect(screen.getByRole('status')).toHaveTextContent('/apps/app{"fieldFrom":"entry:origin"}');
  expect(entryStop('origin','w','me')?.focus?.pair).toBe(pairKey(two));
  expect(entryStop('origin','w','stranger')).toBeUndefined();
  expect(entryStop('origin','other','me')).toBeUndefined();
  expect(JSON.stringify(entryStop('origin','w','me'))).not.toContain('Truck');
  expect(get).not.toHaveBeenCalled();
  expect(list).not.toHaveBeenCalled();
});

it('hides stale text, counts, controls and links on revocation or loss of scope', () => {
  const {rerender} = render(shared({...feed, selected:pairKey(two)}));
  expect(screen.getByText('Two vehicles.')).toBeVisible();
  rerender(shared({...feed,data:{...data,others:[]}}));
  expect(screen.queryByText('Two vehicles.')).toBeNull();
  expect(screen.queryByLabelText('Next insight')).toBeNull();
  for (const change of [{data:undefined}, {viewer:'other'}, {workspace:'elsewhere'}, {app:undefined},
    {data:{...data,enabled:false}}, {data:{...data,goal:{...goal,outcomeIds:['new','changed']}}},
    {data:{...data,proposal:null}}, {data:{...data,others:[],proposal:{...one,request:'/tracks/t?entry=ee'}}},
    {data:{...data,others:[],proposal:{...one,offer:'https://example.org/'}}}]) {
    rerender(shared({...feed,...change}));
    expect(screen.queryByRole('region')).toBeNull();
    expect(screen.queryByRole('link')).toBeNull();
  }
});

it('keeps the open citation stable across refresh but drops it if the citation is withdrawn', () => {
  const {rerender} = render(shared());
  fireEvent.click(screen.getByRole('button',{name:'View evidence'}));
  rerender(shared({...feed,selected:pairKey(two),data:{...data,proposal:two,others:[one]}}));
  expect(screen.getByText('2 of 2')).toBeVisible();
  expect(screen.getByText(/Reduce delays/)).toBeVisible();
  expect(screen.getByRole('link',{name:'Scanner'})).toHaveAttribute('href',one.offer);
  rerender(shared({...feed,data:{...data,proposal:two,others:[]}}));
  expect(screen.queryByText(/Reduce delays/)).toBeNull();
  expect(screen.queryByText(/of 2/)).toBeNull();
  expect(screen.getByText('Two vehicles.')).toBeVisible();
  expect(screen.getByRole('button',{name:'View evidence'})).toHaveAttribute('aria-expanded','false');
});

it('leads a quote-only comparison with the reviewed question and groups each quote under its own source', () => {
  const fallback = {
    ...two, why:'Synergy AI · I’d compare these observations together — “Scan two” and “Truck”.',
    uncertainty:'whether the clocks agree',
  };
  const {rerender} = render(shared({...feed,data:{...data,proposal:fallback,others:[]}}));
  expect(screen.getByText('I’d check whether the clocks agree.')).toBeVisible();
  expect(screen.queryByText(/Scan two/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'View evidence'}));
  const sources = screen.getAllByRole('listitem');
  expect(sources).toHaveLength(2);
  expect(sources[0]).toHaveTextContent('This entry“Truck”');
  const scanner = screen.getByRole('link',{name:'Scanner'});
  expect(sources[1]).toContainElement(scanner);
  expect(scanner.querySelector('blockquote')).toHaveTextContent('“Scan two”');
  expect(scanner).toHaveAccessibleDescription('“Scan two”');
  expect(screen.getAllByText(/clocks agree/)).toHaveLength(1);
  rerender(shared({...feed,data:{...data,proposal:{...fallback,historical:true},others:[]}}));
  expect(screen.getByText(/From an earlier review/)).toBeVisible();
});

it('preserves a distinct explanation and never invents excerpts for a source without quotes', () => {
  const distinct = { ...one, evidence:undefined, why:'Synergy AI · One scan may be missing.' };
  render(shared({...feed,data:{...data,proposal:distinct,others:[]}}));
  expect(screen.getByText('One scan may be missing.')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'View evidence'}));
  expect(screen.queryByText('This entry')).toBeNull();
  expect(screen.getByRole('link',{name:'Scanner'})).toHaveAttribute('href',one.offer);
  expect(screen.getByText('I’d check whether the clocks agree.')).toBeVisible();
});

it('keeps earlier findings identifiable and current ones first', () => {
  render(shared({...feed,data:{...data,proposal:{...one,historical:true}}}));
  expect(screen.getByText('Two vehicles.')).toBeVisible();
  fireEvent.click(screen.getByLabelText('Next insight'));
  expect(screen.getByText(/From an earlier review/)).toBeVisible();
});

const app = {id:'a', workspace_id:'w', installed_package_slug:'synergy-observer',
  source_operational_model_slug:'synergy-observer', lifecycle_state:'active'};
function standalone() {
  return <QueryClientProvider client={new QueryClient()}><MemoryRouter>
    <EntryInsights {...source}/>
  </MemoryRouter></QueryClientProvider>;
}

it('skips the Field read for an unrelated or inactive App, even with the same name', async () => {
  list.mockResolvedValue([{...app, lifecycle_state:'inactive'}, {...app,workspace_id:'other'}, {name:'Synergy'}]);
  await act(async () => { render(standalone()); });
  expect(list).toHaveBeenCalled();
  expect(get).not.toHaveBeenCalled();
  expect(screen.queryByRole('region')).toBeNull();
});

it('revalidates direct reads, discarding an in-flight success after access is refused', async () => {
  list.mockResolvedValue([app]);
  get.mockResolvedValueOnce({data});
  render(standalone());
  expect(await screen.findByText('1 of 2')).toBeVisible();
  expect(get).toHaveBeenCalledWith('/workspaces/w/features/synergy',
    expect.objectContaining({__suppressSystemNotify:true,headers:{'Cache-Control':'no-store'}}));
  let finish!: () => void;
  get.mockImplementationOnce(() => new Promise(resolve => {finish = () => resolve({data});}));
  fireEvent(window,new Event('synergy-progress'));
  get.mockRejectedValueOnce({response:{status:403}});
  await act(async () => {fireEvent(window,new Event('workspace-feature-refresh'));});
  expect(screen.queryByRole('region')).toBeNull();
  await act(async () => {finish();});
  expect(screen.queryByRole('region')).toBeNull();
});
