import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, expect, it, vi } from 'vitest';
import { Explorer } from './SynergyField';
import { pairKey } from './fieldHome';
import { AddEvidence } from './SynergyEvidence';
import type { Suggestion } from './Synergy';

const api = vi.hoisted(() => ({ list: vi.fn(), create: vi.fn() }));
vi.mock('../../api/entryTypes', () => ({ entryTypesApi: api }));
vi.mock('../../api/entries', () => ({ entriesApi: api }));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.resetAllMocks();
  vi.unstubAllGlobals();
});

it('keeps the map quiet until inspection and closes stale advice on replacement or withdrawal', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(520);
  const goal = { title:'Improve uptime', path:'/goal', discovery:'suggested', intent:'Improve uptime',
    labels:{title:'Insight',left:'Source',right:'Related',pluralLeft:'connections',pluralRight:'sources',unit:null,question:'Why?'} };
  const finding: Suggestion = {resource:'Check lock contention', request:'/a', offer:'/b', requestTitle:'Outage',
    offerTitle:'Replication', why:'Synergy AI · Backup coincided with outage.', countercheck:'Verify database clocks.',
    requested:null,available:null,purpose:'discover.v1',action:'none' };
  const view = (items: Suggestion[]) => <MemoryRouter>
    <Explorer id="w" items={items} list={false} setList={()=>{}} goal={goal} />
  </MemoryRouter>;
  const dom=render(view([]));
  dom.rerender(view([finding]));
  expect(screen.queryByText(/Verify database clocks/)).toBeNull();
  const bridge=screen.getByRole('button',{name:'Inspect connection: Check lock contention'});
  expect(bridge).toHaveAttribute('aria-expanded','false');
  fireEvent.click(bridge);
  expect(bridge).toHaveAttribute('aria-expanded','true');
  expect(screen.getByText('Backup coincided with outage.')).toBeVisible();
  expect(screen.getByText(/Verify database clocks/)).toBeVisible();
  fireEvent.keyDown(bridge,{key:'Escape'});
  expect(screen.queryByText(/Verify database clocks/)).toBeNull();
  const stem=dom.container.querySelector('.sf-path-hit')!;
  fireEvent.click(stem);
  expect(bridge).toHaveFocus();
  expect(screen.getByText(/Verify database clocks/)).toBeVisible();
  dom.rerender(view([{...finding,offer:'/c',countercheck:'Compare two release cycles.'}]));
  expect(screen.queryByText(/Verify database clocks/)).toBeNull();
  expect(screen.queryByText(/Compare two release cycles/)).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:/^Check lock contention .*Outage$/}));
  expect(screen.getByText(/Compare two release cycles/)).toBeVisible();
  dom.rerender(view([]));
  expect(screen.queryByText(/Compare two release cycles/)).toBeNull();
});

it('presents one conversational insight and keeps its checks behind deliberate inspection', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(390);
  const goal={title:'Improve uptime',path:'/goal',intent:'Improve uptime',discovery:'suggested',
    labels:{title:'Insight',left:'Source',right:'Related',pluralLeft:'connections',pluralRight:'sources',unit:null,question:'Why?'}};
  const finding:Suggestion={purpose:'discover.v1',resource:'Database load',requested:null,available:null,
    request:'/a',offer:'/b',requestTitle:'Alerts',offerTitle:'Backup log',action:'none',
    why:'Synergy AI · Both logs mention lock contention.',uncertainty:'Whether the times align.',
    countercheck:'Check the clocks.',evidence:['lock contention','Synergy AI · evidence as entered']};
  const probe=(pair:string, items:Suggestion[]=[finding])=><MemoryRouter>
    <Explorer id="w" goal={goal} compact items={items} list={false} setList={()=>{}}
      focusFromFeed={{pair,part:'request'}}/>
  </MemoryRouter>;
  const current=pairKey(finding);
  const dom=render(probe(current));
  const digest=screen.getByRole('button',{name:/Suggested connection.*Both logs/});
  expect(digest).toHaveTextContent('Both logs mention lock contention. I’d check whether the times align.');
  expect(digest).not.toHaveTextContent('Synergy AI');
  expect(screen.queryByText('Check the clocks.')).toBeNull();
  fireEvent.click(digest);
  expect(screen.getByText('Check the clocks.')).toBeVisible();
  expect(dom.container.textContent).not.toMatch(/Why it matters|Still uncertain|What could change this|Next decision/);
  expect(screen.queryByText('Supporting excerpts')).toBeNull();
  const alerts=screen.getByRole('link',{name:'Alerts'});
  expect(alerts).toHaveAttribute('href','/a');
  expect(alerts).toHaveAccessibleDescription('“lock contention”');
  const log=screen.getByRole('link',{name:'Backup log'});
  expect(log).toHaveAttribute('href','/b');
  expect(log).toHaveAccessibleDescription('“Synergy AI · evidence as entered”');
  dom.rerender(probe(''));
  dom.rerender(probe(current));
  expect(screen.queryByText('Check the clocks.')).toBeNull();
  dom.rerender(probe('',[]));
  expect(screen.queryByText(/Both logs|Check the clocks|evidence as entered/)).toBeNull();
});

it('preserves a draft across transient access revalidation without retargeting it', async () => {
  const refresh=vi.fn();
  const view=(track?:string)=><AddEvidence track={track} refresh={refresh}/>;
  const dom=render(view('first'));
  fireEvent.click(screen.getByText('Add evidence'));
  const fill=(name:string,value:string)=>fireEvent.change(screen.getByLabelText(name),{target:{value}});
  fill('Observation','Support volume dropped');
  fill('Details (optional)','Queue reduced on Monday.');
  const save=screen.getByRole('button',{name:'Save evidence'});
  expect(save).toBeDisabled();
  fill('Source or reference','Local test');
  dom.rerender(view());
  expect(save).toBeDisabled();
  dom.rerender(view('other'));
  expect(save).toBeDisabled();
  dom.rerender(view('first'));
  expect(save).toBeEnabled();
  api.list.mockResolvedValue([{id:'type',name:'Evidence',track_id:'first'}]);
  api.create.mockRejectedValueOnce(new Error('unconfirmed')).mockResolvedValueOnce({id:'ok'});
  fireEvent.click(save);
  await screen.findByText(/Save could not be confirmed/);
  expect(refresh).not.toHaveBeenCalled();
  expect(screen.getByLabelText('Observation')).toHaveValue('Support volume dropped');
  fireEvent.click(save);
  await waitFor(()=>expect(refresh).toHaveBeenCalledTimes(1));
  expect(api.create).toHaveBeenLastCalledWith({
    track_id:'first', type:'evidence', type_id:'type', title:'Support volume dropped',
    body:'Queue reduced on Monday.', custom_fields:{source:'Local test'},
  });
});
