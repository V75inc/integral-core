import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PurposeField, identity } from './PurposeField';
import type { Suggestion } from './Synergy';

const match: Suggestion = {
  request: '/tracks/learning?entry=need', offer: '/tracks/volunteers?entry=offer',
  requestTitle: 'Linden coding lab', offerTitle: 'Saturday volunteers',
  resource: 'Web mentors', requested: 2, available: 3, action: 'none',
  purpose: 'resources.v1', why: 'The same workshop.', conversation: 'staff', message: 'mentors',
};
const gap = {
  request: '/tracks/learning?entry=internet', requestTitle: 'Linden internet',
  requested: 1, resource: 'Mobile hotspots',
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function setup() {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(520);
  const select = vi.fn();
  const view = (items: Suggestion[], list = false) => (
    <MemoryRouter>
      <PurposeField id="workspace" compact goal={{title:'Grow Guyana’s tech ecosystem',path:'/goal'}}
        items={items} list={list} gaps={[gap]} focus={{pair:identity(match),part:'offer'}}
        select={select} onExit={vi.fn()} setList={vi.fn()} />
    </MemoryRouter>
  );
  const root = render(view([match]));
  return {select, update:(items: Suggestion[], list = false)=>root.rerender(view(items,list))};
}

describe('Purpose Field', () => {
  it('maps independent need and offer targets to one live pair', () => {
    const {select}=setup();
    fireEvent.click(screen.getByRole('button',{name:/Web mentors · Suggested/}));
    expect(select).toHaveBeenLastCalledWith({pair:identity(match),part:'request'});
    fireEvent.click(screen.getByRole('button',{name:/Saturday volunteers/}));
    expect(select).toHaveBeenLastCalledWith({pair:identity(match),part:'offer'});
    expect(screen.getByRole('link',{name:'Open in Chat'}).getAttribute('href')).toBe('/agent?thread=staff');
    expect(screen.queryByText('Follow up')).toBeNull();
  });

  it('removes obsolete source details, actions and recipient links on revalidation', () => {
    const {update,select}=setup();
    update([]);
    expect(screen.queryByRole('link',{name:'Open in Chat'})).toBeNull();
    expect(screen.queryByText(/Saturday volunteers/)).toBeNull();
    fireEvent.click(screen.getByRole('button',{name:/Mobile hotspots/}));
    expect(select).toHaveBeenLastCalledWith({pair:gap.request,part:'request'});
    update([],true);
    expect(screen.getByRole('link',{name:'Request'}).getAttribute('href')).toBe(gap.request);
    expect(screen.queryByRole('link',{name:'Offer'})).toBeNull();
  });

  it('keeps a reported shortfall distinct from a successful result', () => {
    const {update}=setup();
    update([{...match,progress:{reference:'proposal',revision:2,stage:'observed',target:2,
      observed:1,note:'One volunteer delivered a workshop.',recorded:10,advice:'1 still needed.'}}]);
    expect(screen.getByText('Reported')).toBeTruthy();
    expect(screen.getByText(/1 still needed/)).toBeTruthy();
  });
});

it('renders a qualitative connection without resource or quantity assumptions', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  const labels={title:'Relate observations to the archive',left:'Observation',right:'Reference',
    pluralLeft:'observations',pluralRight:'references',unit:null,question:'Compare dates and locations.'};
  const item={...match,purpose:'archives.v1',labels,resource:'Shoreline change',requested:null,
    available:null,requestTitle:'Field notes',offerTitle:'Coastline survey',why:'Compare dates and locations.'};
  const root=render(<MemoryRouter>
    <PurposeField id="workspace" compact goal={{title:'Coastal history',path:'/goal',labels}}
      items={[item]} list={false} gaps={[]} focus={{pair:identity(item),part:'offer'}}
      select={vi.fn()} onExit={vi.fn()} setList={vi.fn()} />
  </MemoryRouter>);
  expect(screen.getByRole('link',{name:'Observation'}).getAttribute('href')).toBe(item.request);
  expect(screen.getByRole('link',{name:'Reference'}).getAttribute('href')).toBe(item.offer);
  expect(screen.getByText(labels.question)).toBeTruthy();
  expect(root.container.querySelector('.sf-constellation')?.getAttribute('data-sparse')).toBe('true');
  expect(root.container.innerHTML).not.toMatch(/null offered|needed|Open need|Follow up|>Request |\bOffer\b/);
});

it('keeps the chosen target, scope, unresolved question and both sources together', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  const goal = {
    title: 'Coastal change', path: '/tracks/goals?entry=goal',
    intent: 'Understand coastal retreat.', target: 'Compare two historical baselines',
    focus: 'Look for independent surveys', scope: {tracks: 2}, discovery: 'daily_limit',
    labels: {title:'Insights', left:'Source', right:'Connected entry', pluralLeft:'connections', pluralRight:'entries',unit:null,question:'Review both sources.'},
  };
  const item = {...match, requested:null,available:null,resource:'Baseline',requestTitle:'Journal',
    offerTitle:'Survey',why:'Two records use the same landmark.',uncertainty:'Different tides are possible.',
    nextDecision:'Are the reference points comparable?',evidence:['A diary','A survey']};
  render(<MemoryRouter><PurposeField id="workspace" compact goal={goal} items={[item]}
    list={false} gaps={[]} focus={{pair:identity(item),part:'request'}}
    select={vi.fn()} onExit={vi.fn()} setList={vi.fn()}/></MemoryRouter>);
  expect(screen.getByRole('link',{name:'Coastal change'}).getAttribute('href')).toBe(goal.path);
  expect(screen.getByText(/Compare two historical/)).toBeVisible();
  fireEvent.click(screen.getByText(/2 approved Tracks/));
  expect(screen.getByText(/Understand coastal retreat/)).toBeVisible();
  expect(screen.getByText(/independent surveys/)).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Daily review limit');
  expect(screen.getByText(/Different tides/)).toBeVisible();
  expect(screen.getByText(/reference points/)).toBeVisible();
  fireEvent.click(screen.getByText('Supporting excerpts'));
  expect(screen.getByText(/A diary/)).toBeVisible();
  expect(screen.getByText(/A survey/)).toBeVisible();
});
