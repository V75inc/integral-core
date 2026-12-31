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
