import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PurposeField, identity, orderedNeeds } from './PurposeField';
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
  it('keeps evidence with its own list result through search, map selection and withdrawal', () => {
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
    const select = vi.fn();
    const setList = vi.fn();
    const goal = {title:'Dispatch', path:'/goal', discovery:'suggested', outcomes:['Reduce delays', 'Cut costs'],
      labels:{title:'Insights',left:'First',right:'Second',pluralLeft:'connections',pluralRight:'sources',unit:null,question:'Review both.'}};
    const item: Suggestion = {
      ...match, conversation:undefined, purpose:'discover.v1', resource:'Printer timing', goalIndex:0,
      requestTitle:'Departure sheet', offerTitle:'Station audit', requested:null, available:null,
      why:'Synergy AI · The two intervals overlap.', uncertainty:'whether the clocks agree',
      evidence:['late departure','spool empty'], countercheck:'Check the print queue.',
    };
    const other = {...item, resource:'Missed collection', goalIndex:1, offer:'/tracks/log?entry=other',
      why:'A second trip may be needed.', evidence:['late departure','missed load'] as [string,string]};
    const view = (items: Suggestion[]) => <MemoryRouter><PurposeField id="workspace" compact goal={goal}
      items={items} list gaps={[]} focus={undefined} select={select} onExit={vi.fn()} setList={setList}/></MemoryRouter>;
    const root = render(view([item, other]));
    const row = within(screen.getByRole('article',{name:item.resource}));
    expect(row.getByText('Outcome 1')).toBeVisible();
    expect(row.getByText('The two intervals overlap.')).not.toHaveAttribute('aria-live');
    expect(screen.queryByRole('list',{name:'Cited entries'})).toBeNull();
    const trigger = row.getByRole('button',{name:'View evidence'});
    fireEvent.click(trigger);
    expect(screen.getByText('Reduce delays')).toBeVisible();
    expect(screen.getAllByRole('list',{name:'Cited entries'})).toHaveLength(1);
    const link = row.getByRole('link',{name:/Station audit/});
    expect(link).toHaveAttribute('href',item.offer);
    fireEvent.keyDown(link,{key:'Escape'});
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAttribute('aria-expanded','false');
    fireEvent.click(row.getByRole('button',{name:'Show on map'}));
    expect(select).toHaveBeenCalledWith({pair:identity(item),part:'match'});
    expect(setList).toHaveBeenCalledWith(false);
    fireEvent.change(screen.getByPlaceholderText('Search connections and evidence'),{target:{value:'spool'}});
    expect(screen.getByText(/spool empty/)).toBeVisible();
    expect(screen.queryByRole('article',{name:other.resource})).toBeNull();
    root.rerender(view([other]));
    expect(screen.queryByText(/spool empty/)).toBeNull();
    expect(screen.getByText(/No matching connections/)).toBeVisible();
  });

  it('distinguishes an earlier authorized finding from the current review', () => {
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
    const goal={title:'Compare historical positions',path:'/comparison',discovery:'suggested',
      labels:{title:'Insights',left:'Source',right:'Connected entry',pluralLeft:'connections',pluralRight:'entries',unit:null,question:'Review both sources.'}};
    const view=(historical:boolean)=><MemoryRouter><PurposeField id="workspace" compact goal={goal}
      items={[{...match, historical, requested:null, available:null, purpose:'discover.v1',
        why:'Synergy AI · Compare the two dates.'}]} list gaps={[]} focus={undefined}
      select={vi.fn()} onExit={vi.fn()} setList={vi.fn()}/></MemoryRouter>;
    const root=render(view(true));
    expect(screen.getByText(/From an earlier review · Compare the two dates/)).toBeVisible();
    root.rerender(view(false));
    expect(screen.queryByText(/From an earlier review/)).toBeNull();
    expect(screen.getByText(/Compare the two dates/)).toBeVisible();
  });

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
  const summary=screen.getByText('Outcome details',{selector:'summary'});
  expect(screen.getByText(/Compare two historical/)).not.toBeVisible();
  fireEvent.click(summary);
  expect(screen.getByText(/2 approved Tracks/)).toBeVisible();
  expect(screen.getByText(/Compare two historical/)).toBeVisible();
  expect(screen.getByText(/Understand coastal retreat/)).toBeVisible();
  expect(screen.getByText(/independent surveys/)).toBeVisible();
  expect(screen.getByRole('status')).toHaveTextContent('Daily review limit');
  expect(screen.queryByText(/Different tides/)).toBeNull();
  fireEvent.click(summary);
  expect(screen.getByText(/Different tides/)).toBeVisible();
  expect(screen.getByText(/reference points/)).toBeVisible();
  fireEvent.click(screen.getByText('Supporting excerpts'));
  expect(screen.getByText(/A diary/)).toBeVisible();
  expect(screen.getByText(/A survey/)).toBeVisible();
});

it('filters only current Field evidence and drops a withdrawn hit', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  const goal={title:'Departures',path:'/tracks/a?entry=g',discovery:'suggested',controlled:true,scope:{excerpts:2}};
  const item={...match,requestTitle:'Test source',evidence:['Waited for labels','Disk backup']};
  const other={...match,request:'/tracks/a?entry=c',requestTitle:'Different evidence',offer:'/tracks/a?entry=d'};
  const view=(items:Suggestion[])=><MemoryRouter><PurposeField id="w" goal={goal} compact={false}
    items={items} gaps={[]} list setList={()=>{}} select={()=>{}} onExit={()=>{}}/></MemoryRouter>;
  const root=render(view([item,other]));
  expect(screen.getByText('Fictional example')).toBeVisible();
  fireEvent.change(screen.getByLabelText('Search connections and evidence'),{target:{value:'BACKUP   labels'}});
  expect(screen.queryByText('Different evidence')).toBeNull();
  expect(screen.getByRole('heading',{name:item.requestTitle})).toBeVisible();
  root.rerender(view([other]));
  expect(screen.queryByText(item.requestTitle)).toBeNull();
  expect(screen.getByText('No matching connections in this Field.')).toBeVisible();
});

it('tests the assumption without changing either source or invoking an operation', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  const goal={title:'Departures',path:'/tracks/a?entry=g',discovery:'suggested',controlled:true,scope:{excerpts:2},
    labels:{title:'Connection',left:'First',right:'Second',pluralLeft:'connections',pluralRight:'sources',unit:null,question:'Why?'}};
  const item:Suggestion={...match,requestTitle:'Dispatch',offerTitle:'Printer',requested:null,available:null,
    countercheck:'If the clocks differ, verify the windows.',why:'Clock readings overlap.',resource:'Shared interval',
    comparison:{first:[960,972],second:[960,972]},conversation:undefined,related:[{kind:'Decision',title:'Compare clocks',path:'/tracks/c?entry=c'}]};
  const select=vi.fn();
  render(<MemoryRouter><PurposeField id="w" goal={goal} compact={false}
    items={[item]} gaps={[]} list setList={()=>{}} select={select} onExit={()=>{}}/></MemoryRouter>);
  fireEvent.click(screen.getByText('Test the timing assumption'));
  expect(screen.getByRole('status')).toHaveTextContent('12 minutes in common');
  fireEvent.click(screen.getByRole('button',{name:'12 min offset'}));
  expect(screen.getByRole('status')).toHaveTextContent('No overlap under this assumption');
  expect(screen.getByRole('link',{name:/Compare clocks/})).toHaveAttribute('href','/tracks/c?entry=c');
  expect(screen.queryByText('Open in Chat')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'As recorded'}));
  expect(screen.getByRole('status')).toHaveTextContent('12 minutes in common');
  expect(select).not.toHaveBeenCalled();
});

it('separates evidence on a narrow Field and keeps discovery order despite source IDs', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(288);
  const item={...match,request:'/tracks/z',requestTitle:'Departure log',offerTitle:'Server backup',
    requested:null,available:null,countercheck:'Check that clocks agree.',resource:'Overlapping intervals'};
  const old={...item,request:'/tracks/a'};
  expect(orderedNeeds([item,old],[],'suggested')).toEqual([item,old]);
  const select=vi.fn();
  render(<MemoryRouter><PurposeField id="w" compact={false} items={[item]} gaps={[]}
    goal={{title:'Departures',path:'/goals',discovery:'suggested'}} list={false}
    focus={{pair:identity(item),part:'request'}} select={select} onExit={vi.fn()} setList={vi.fn()}/></MemoryRouter>);
  for(const [title,part] of [['Departure log','request'],['Server backup','offer']]){
    const button=screen.getByRole('button',{name:new RegExp(title)});
    expect(button).toHaveTextContent(title);
    fireEvent.click(button);
    expect(select).toHaveBeenLastCalledWith({pair:identity(item),part});
  }
  expect(screen.getByRole('heading',{name:/Overlapping intervals/})).toHaveTextContent('Suggested');
});


it('explains a checked lead with the reviewed entries, dropping the receipt after withdrawal', () => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
  const goal={title:'Reduce delays',path:'/apps/s',discovery:'suggested',intent:'Reduce delays',
    followUp:true, reviewsLeft:0,scope:{tracks:2}};
  const receipt={checked:true,candidates:2,sources:[
    {title:'Station audit',path:'/tracks/e?entry=a'}, {title:'Shift roster',path:'/tracks/t?entry=b'},
  ]};
  const view=(live:boolean, pending=false)=><MemoryRouter><PurposeField id="w" compact={false}
    goal={{...goal,review:live?receipt:undefined,discovery:live?(pending?'daily_limit':'suggested'):'stale'}}
    items={live?[match]:[]} gaps={[]} list={false} setList={()=>{}} select={()=>{}} onExit={()=>{}}/></MemoryRouter>;
  const root=render(view(true));
  fireEvent.click(screen.getByText('Outcome details',{selector:'summary'}));
  const review=screen.getByText(/2 entries reviewed/);
  expect(review).toBeVisible();
  expect(screen.getByText(/2 possible connections/)).not.toBeVisible();
  fireEvent.click(review);
  expect(screen.getByText(/2 possible connections/)).toBeVisible();
  expect(screen.getByRole('link',{name:/Shift roster/})).toHaveAttribute('href',receipt.sources[1].path);
  expect(screen.getByText(/Daily review limit/)).toBeVisible();
  root.rerender(view(true, true));
  expect(screen.getByRole('status')).toHaveTextContent('last completed review');
  expect(screen.getByText(/Station audit/)).toBeVisible();
  root.rerender(view(false));
  expect(screen.queryByText(/Station audit|Shift roster|entries reviewed/)).toBeNull();
});

it('explores parallel goals without inventing links or keeping withdrawn advice',()=>{
  vi.stubGlobal('ResizeObserver',class{observe(){} disconnect(){}});
  vi.spyOn(HTMLElement.prototype,'clientWidth','get').mockReturnValue(400);
  const goal={title:'Reduce delays',intent:'Reduce delays',path:'/goal',discovery:'suggested',
    outcomes:['Reduce delays','Save fuel','Monitor cooling'],
    labels:{title:'Connection',left:'First',right:'Second',pluralLeft:'connections',pluralRight:'sources',unit:null,question:'Why?'}};
  const base={...match,requested:null,available:null,purpose:'discover.v1',goalIndex:0,resource:'First',
    why:'A delayed signature may be relevant.',conversation:undefined};
  const other={...base,request:'/r',offer:'/s',goalIndex:1,resource:'Second',why:'Compare the two routes.'};
  const select=vi.fn();
  const view=(items:Suggestion[],list=false)=><MemoryRouter><PurposeField id="w" goal={goal} compact={false}
    items={items} gaps={[]} list={list} setList={()=>{}} select={select} onExit={()=>{}}/></MemoryRouter>;
  const root=render(view([other,base]));
  expect(screen.getByText('3 outcomes · 2 insights')).toBeVisible();
  expect(screen.getByText('A delayed signature may be relevant.')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Next insight'}));
  expect(screen.getByText('Compare the two routes.')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'Inspect connection: Second'}));
  expect(select).toHaveBeenLastCalledWith({pair:identity(other),part:'match'});
  root.rerender(view([base]));
  expect(screen.queryByText('Compare the two routes.')).toBeNull();
  expect(screen.getAllByText('No suggestion yet')).toHaveLength(2);
  root.rerender(view([other,base],true));
  fireEvent.change(screen.getByLabelText('Search connections and evidence'),{target:{value:'fuel'}});
  expect(screen.getByText('Compare the two routes.')).toBeVisible();
  expect(screen.queryByText('A delayed signature may be relevant.')).toBeNull();
});

describe('Unified purpose map',()=>{
  function renderNetwork(unlinked=false,inspect=false,outside=false) {
    vi.stubGlobal('ResizeObserver',class{observe(){} disconnect(){}});
    vi.spyOn(HTMLElement.prototype,'clientWidth','get').mockReturnValue(380);
    const goal={title:'Dispatch',intent:'Dispatch',path:'/goal',discovery:'suggested',
      outcomes:['Reduce delays','Reduce loss','Keep fuel costs flat'],scope:{tracks:2},
      labels:{title:'Connection',left:'First',right:'Second',pluralLeft:'connections',pluralRight:'sources',unit:null,question:'Why?'}};
    const first={...match,requested:null,available:null,purpose:'discover.v1',goalIndex:0,
      resource:'A',why:'A gate opened late.',conversation:undefined,requestTitle:'Gate log',offerTitle:'Shared log'};
    const second={...first,goalIndex:1,resource:'B',why:'Cooling was interrupted.',
      request:first.offer,requestTitle:'Shared log',offer:'/other',offerTitle:'Compressor test'};
    const third={...first,resource:'C',why:'Check the alternate route.',request:'/route',requestTitle:'Route'};
    const pairs=[first,second,third];
    const select=vi.fn();
    const view=(items:Suggestion[])=><MemoryRouter><PurposeField id="w" goal={goal} compact={false}
      unlinked={unlinked} focus={inspect ? {pair:identity(first), part:'offer'} : undefined}
      filter={outside ? vi.fn() : undefined} sourceCount={outside ? ()=>0 : undefined}
      items={items} gaps={[]} list={false} setList={()=>{}} select={select} onExit={()=>{}}/></MemoryRouter>;
    const root=render(view(pairs));
    return {select,update:(items:Suggestion[])=>root.rerender(view(items)),pairs,el:root.container};
  }

  it('uses the Field bullseye for the root and insights, retaining numbered outcomes and document cues',()=>{
    const {el}=renderNetwork();
    expect(el.querySelector('.sf-origin .lucide-target')).toHaveAttribute('aria-hidden','true');
    expect(el.querySelectorAll('[data-vertex="insight"] .lucide-target')).toHaveLength(3);
    expect(el.querySelectorAll('[data-vertex="goal"] .lucide-target')).toHaveLength(0);
    expect(el.querySelector('.sf-network .lucide-file-text')).toBeTruthy();
    expect(el.querySelector('.sf-network .lucide-sparkles')).toBeNull();
    expect(screen.getByRole('button',{name:'Inspect connection: A'})).toBeEnabled();
  });

  it('keeps the selected goal and its guidance together and returns focus to the disclosure',()=>{
    const {el}=renderNetwork();
    const toggle=screen.getByRole('button',{name:/3 outcomes · 3 insights · Outcome details/});
    fireEvent.click(toggle);
    const mission=el.querySelector('.sf-mission')!;
    expect(mission).toBeVisible();
    expect(toggle).toHaveAttribute('aria-controls',mission.id);
    expect(mission.querySelectorAll('.sf-goal-name')).toHaveLength(3);
    expect(el.querySelector('.sf-lead > span')).toBeNull();
    expect(mission.compareDocumentPosition(el.querySelector('.sf-network')!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    fireEvent.keyDown(toggle,{key:'Escape'});
    expect(mission).not.toBeVisible();
    expect(toggle).toHaveFocus();
    expect(el.querySelector('.sf-lead')).toHaveTextContent('Reduce delays');
  });

  it('pairs each quote with its own source, distinguishes uncertainty and drops withdrawn text',()=>{
    const {el,pairs,update}=renderNetwork(false,true);
    const entry={...pairs[0],evidence:['opens at 10:30','closed until 11:00'],
      uncertainty:'whether the shift had ended',countercheck:'If it had, the lead weakens.'};
    update([entry,pairs[1]]);
    const summary=screen.getByRole('button',{name:/A gate opened late. I’d check whether the shift had ended/});
    expect(summary).toHaveAttribute('aria-expanded','true');
    const refs=el.querySelectorAll('.sf-references a');
    expect(refs).toHaveLength(2);
    expect(refs[0]).toHaveAttribute('href',entry.request);
    expect(refs[0]).toHaveTextContent('Gate log“opens at 10:30”');
    expect(refs[1]).toHaveAttribute('href',entry.offer);
    expect(refs[1]).toHaveTextContent('Shared log“closed until 11:00”');
    expect(el.querySelector('.sf-checks')).toHaveTextContent('If it had, I’d give this less weight.');
    expect(screen.queryByText('Supporting excerpts')).toBeNull();
    update([pairs[1]]);
    expect(el).not.toHaveTextContent('opens at 10:30');
    expect(el).not.toHaveTextContent('the shift had ended');
  });

  it('uses the reviewed check for a quote-only brief, keeping each excerpt under its own link',()=>{
    const {el,pairs,update}=renderNetwork(false,true);
    const item={...pairs[0],evidence:['last departure','missing signature'],
      why:'Synergy AI · I’d compare these observations together — “last departure” and “missing signature”.',
      uncertainty:'whether the records use the same time zone'};
    update([item,pairs[1]]);
    expect(el.querySelector('.sf-words')?.textContent).toBe('I’d check whether the records use the same time zone.');
    expect(el.querySelector('.sf-citations')).toHaveTextContent('Hide evidence');
    expect(el.querySelector('.sf-lead')).toHaveTextContent('Reduce delays');
    const links=screen.getByRole('list',{name:'Cited entries'}).querySelectorAll('a');
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAccessibleName('Gate log');
    expect(links[0]).toHaveAccessibleDescription('“last departure”');
    expect(links[1]).toHaveAccessibleName('Shared log');
    expect(links[1]).toHaveAccessibleDescription('“missing signature”');
    expect(links[1]).toHaveAttribute('aria-current','true');
    expect(el.querySelectorAll('.sf-references blockquote')).toHaveLength(2);
    update([{...item,historical:true},pairs[1]]);
    expect(el.querySelector('.sf-words')).toHaveTextContent('From an earlier review');
  });

  it('leaves every edge neutral on an unlinked feed row without removing the map',()=>{
    const {el}=renderNetwork(true);
    expect(el.querySelectorAll('[data-vertex=insight]')).toHaveLength(3);
    expect(el.querySelectorAll('.sf-network [aria-pressed=true],path[data-active=true]')).toHaveLength(0);
    expect(screen.queryByText('A gate opened late.')).toBeNull();
    expect(screen.getByText(/No connection identified/)).toBeVisible();
  });

  it('exposes all alternatives for shared evidence and no inert feed filter',()=>{
    const {el,update,pairs}=renderNetwork(false,true,true);
    expect(el.querySelectorAll('.sf-crosslinks button')).toHaveLength(2);
    expect(screen.queryByRole('button',{name:/Show linked/})).toBeNull();
    expect(screen.getByText(/outside the current feed/)).toBeVisible();
    fireEvent.click(screen.getByText('Ask about this insight'));
    fireEvent.click(screen.getByRole('button',{name:'How does this help?'}));
    expect(el.querySelector('.sf-questions [role=status]')).toHaveTextContent('A gate opened late.');
    update([pairs[1]]);
    expect(el.querySelector('.sf-questions')).toBeNull();
    expect(el).not.toHaveTextContent('A gate opened late.');
  });

  it('draws every insight once on the same map, reusing records across goals and roles',()=>{
    const {el,pairs,select,update}=renderNetwork();
    expect(el.querySelectorAll('.sf-edges')).toHaveLength(1);
    expect(el.querySelectorAll('path[data-kind=group]')).toHaveLength(3);
    expect(el.querySelectorAll('path[data-kind=insight]')).toHaveLength(3);
    expect(el.querySelectorAll('path[data-kind=citation]')).toHaveLength(6);
    expect(el.querySelectorAll('[data-vertex=source]')).toHaveLength(4);
    const shared=screen.getByRole('button',{name:'Shared log · 3 connections'});
    fireEvent.click(shared);
    expect(select).toHaveBeenLastCalledWith({pair:identity(pairs[0]),part:'offer'});
    fireEvent.click(screen.getByRole('button',{name:'Previous insight'}));
    fireEvent.click(shared);
    expect(select).toHaveBeenLastCalledWith({pair:identity(pairs[1]),part:'request'});
    update([pairs[0]]);
    expect(screen.queryByText(/Cooling was interrupted/)).toBeNull();
    expect(screen.queryByRole('button',{name:/Compressor test|3 connections/})).toBeNull();
    expect(el.querySelectorAll('[data-vertex=source]')).toHaveLength(2);
    expect(el.querySelectorAll('path[data-kind=citation]')).toHaveLength(2);
  });

  it('narrows to the same goal, cycles only that subset and restores the whole Field',()=>{
    const {el}=renderNetwork();
    fireEvent.click(screen.getByRole('button',{name:/Focus on outcome 1/}));
    expect(el.querySelectorAll('[data-vertex=goal]')).toHaveLength(1);
    expect(el.querySelectorAll('[data-vertex=insight]')).toHaveLength(2);
    expect(el.querySelectorAll('[data-vertex=source]')).toHaveLength(3);
    fireEvent.click(screen.getByRole('button',{name:'Next insight'}));
    expect(screen.getByText('Check the alternate route.')).toBeVisible();
    fireEvent.click(screen.getByRole('button',{name:'All outcomes'}));
    expect(screen.getByText('Check the alternate route.')).toBeVisible();
    expect(el.querySelectorAll('[data-vertex=goal]')).toHaveLength(3);
    fireEvent.click(screen.getByRole('button',{name:/Focus on outcome 3/}));
    expect(el.querySelectorAll('[data-vertex=source]')).toHaveLength(0);
    expect(el.querySelectorAll('path[data-kind]')).toHaveLength(0);
    expect(screen.queryByText('Check the alternate route.')).toBeNull();
  });

  it('keeps different findings about the same two sources distinct across goals',()=>{
    const {el,pairs,update}=renderNetwork();
    const same={...pairs[0],goalIndex:1,why:'Look beyond the gate.'};
    expect(identity(same)).not.toBe(identity(pairs[0]));
    update([pairs[0],same]);
    expect(el.querySelectorAll('[data-vertex=source]')).toHaveLength(2);
    expect(el.querySelectorAll('[data-vertex=insight]')).toHaveLength(2);
    fireEvent.click(screen.getByRole('button',{name:'Next insight'}));
    expect(screen.getByText('Look beyond the gate.')).toBeVisible();
  });
});
