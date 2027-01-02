import { expect, it } from 'vitest';
import { fieldGraph, fieldLayout } from './fieldGraph';
import type { Suggestion } from './Synergy';

const labels=['Dispatch','Cold storage','Fuel'];
function proposal(goalIndex:number, request:string, offer:string):Suggestion {
  return {goalIndex,request,offer,why:'Check both logs.',resource:'Test',purpose:'discover.v1',
    requested:null,available:null,action:'none',requestTitle:'Log',offerTitle:'Log'};
}
const items=labels.map((_,i)=>proposal(i,'a'+i,'b'+i));
it('retains distinct records with equal titles, collapses replay and uses current permissions only',()=>{
  const full=fieldGraph(labels,[...items,...items]);
  expect(full.records).toHaveLength(6);
  expect(full.goals.flatMap(g=>g.insights)).toHaveLength(3);
  const reduced=fieldGraph(labels,[items[0],proposal(4,'absent','forbidden')]);
  expect(reduced.records.map(r=>r.path)).toEqual(['a0','b0']);
  expect(reduced.goals[1].insights).toEqual([]);
});
it.each([240,280,310,350,412,490,500,685,768,920,1170])('keeps nodes separate at %i px including shared and dense inputs',width=>{
  for (const extra of [0,1,3,7,19]) {
    const inputs=items.concat(Array.from({length:extra},(_,i)=>proposal(i%3,'b1','event'+i)));
    const graph=fieldGraph(labels,inputs);
    const {position,height}=fieldLayout(graph,width);
    const coords=[position('field'),...graph.goals.map(position),...inputs.map(position),...graph.records.map(position)];
    if (extra===0 && width>=280) expect(height).toBeLessThan(400);
    coords.forEach(({x,y},i)=>{
      const pad=Math.min(Math.min(x,100-x)*width/100,y,height-y);
      expect(pad).toBeGreaterThanOrEqual(24);
      for(const other of coords.slice(0,i)) {
        expect(Math.max(Math.abs(x-other.x)*width/100,Math.abs(y-other.y))).toBeGreaterThanOrEqual(46);
      }
    });
  }
});

it.each([340,394,440,540,790])('retains clear 44px targets on short split views at %i px',width=>{
  const graph=fieldGraph(labels,items);
  const {position,height}=fieldLayout(graph,width,240);
  const coords=[position('field'),...graph.goals.map(position),...items.map(position),...graph.records.map(position)];
  coords.forEach(({x,y},i)=>{
    expect(Math.min(y,height-y,width*Math.min(x,100-x)/100)).toBeGreaterThanOrEqual(22);
    for(const other of coords.slice(0,i)){
      expect(Math.max(Math.abs(x-other.x)*width/100,Math.abs(y-other.y))).toBeGreaterThanOrEqual(44);
    }
  });
});

it('keeps two findings on a sloped radial axis, with one point for shared evidence',()=>{
  const pair=[proposal(0,'x','y'),proposal(1,'x','y')];
  const graph=fieldGraph(labels.slice(0,2),pair);
  expect(graph.records).toHaveLength(2);
  const {position}=fieldLayout(graph,960);
  const [a,b]=pair.map(position);
  expect(Math.abs(a.y-b.y)).toBeGreaterThan(90);
  expect(position('field').x).toBeCloseTo(50,0);
});
