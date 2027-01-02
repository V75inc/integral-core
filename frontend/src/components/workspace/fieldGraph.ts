import type { Suggestion } from './Synergy';
import { pairKey } from './fieldHome';

type Spot = {x:number; y:number};
type Citation = {item:Suggestion; part:'request'|'offer'};
type RecordNode = {path:string; citations:Citation[]};
type GoalNode = {index:number; label:string; insights:Suggestion[]};

// This is a projection of the current authorised response, never a second
// source of truth. A goal owns a finding, not a copy of its source records.
export function fieldGraph(labels:string[], items:Suggestion[], lens?:number) {
  const byPath = new Map<string, RecordNode>();
  const seen = new Set<string>();
  const goals:GoalNode[] = labels.map((label,index)=>({index,label,insights:[]}));
  for (const item of items) {
    const index=item.goalIndex ?? (labels.length===1 ? 0 : -1);
    const goal=goals[index];
    if (!goal || (lens!==undefined && index!==lens) || seen.has(pairKey(item))) continue;
    seen.add(pairKey(item));
    goal.insights.push(item);
    for (const part of ['request','offer'] as const) {
      // Entry routes come from Integral's entry_path. Never infer shared
      // identity from equal titles, adjacent positions, or similar wording.
      const path=item[part];
      if (!byPath.has(path)) byPath.set(path,{path,citations:[]});
      byPath.get(path)!.citations.push({item,part});
    }
  }
  return {
    goals:goals.filter(g=>lens===undefined || lens===g.index),
    records:[...byPath.values()],
  };
}

type Graph = ReturnType<typeof fieldGraph>;
type Point = GoalNode | RecordNode | Suggestion | 'field';

// Fit the orbit to the *pane*, including a narrow Hybrid companion.
// Neither selection nor tooltip state participates in the layout.
export function fieldLayout({goals,records}:Graph, width:number, maxHeight=Infinity) {
  const places=new Map<Point, Spot>();
  const count=goals.reduce((n,g)=>n+Math.max(1,g.insights.length),0);
  const many=goals.length>1;
  const root=many ? 'field' : goals[0];
  const tall=width<500;
  const height=Math.min(maxHeight,count>5 ? Math.min(580,386+14*(count-5)) :
    many ? (tall ? 358 : 392) : (tall ? 264 : 306));
  const position=(key:Point)=>places.get(key)!;
  const place=(key:Point, x:number,y:number)=>places.set(key,{x,y});
  // X is a percentage. Y is an absolute distance to retain finger clearance.
  const radius=Math.max(0,50-100*(tall ? 32 : Math.min(82,width*.09))/width);
  const orbit=(angle:number,r:number)=>({
    x:50+radius*r*Math.cos(angle),
    y:height/2+(height/2-32)*r*Math.sin(angle),
  });
  if (!many && count===1) {
    const [goal]=goals;
    const [item]=goal.insights;
    if (!item) {
      place(goal,50,66);
      return {position,height:132};
    }
    place(goal,50,52);
    place(item,50,137);
    records.forEach((source,i)=>place(source,50+(i?1:-1)*radius*.77,184));
    return {position,height:242};
  }
  if (count<=14) {
    const step=2*Math.PI/count;
    const start=count===2 ? -Math.PI*.68 : -Math.PI/2-step*(count-1)/2;
    const sources=new Map<string,number[]>();
    let slot=0;
    place(root,50,height/2);
    for (const g of goals) {
      const size=Math.max(1,g.insights.length);
      const mid=start+(slot+(size-1)/2)*step;
      if (many) places.set(g,orbit(mid-.09,g.insights.length ? .39 : .63));
      for (const [j,item] of g.insights.entries()) {
        const a=start+(slot+j)*step;
        places.set(item,orbit(a+.045, many ? .715 : .55));
        for (const [k,path] of [item.request,item.offer].entries()) {
          const bearings=sources.get(path)??[];
          bearings.push(a+(k ? 1 : -1)*Math.min(.88,step*.24));
          sources.set(path,bearings);
        }
      }
      slot+=size;
    }
    for (const record of records) {
      const angles=sources.get(record.path)!;
      const x=angles.reduce((s,a)=>s+Math.cos(a),0);
      const y=angles.reduce((s,a)=>s+Math.sin(a),0);
      places.set(record,orbit(Math.atan2(y,x),1));
    }
    const reserved=[...places.values()];
    const clearance=height<300 ? 46 : tall ? 48 : 54;
    // Very narrow panes compress the horizontal radius. Resolve small
    // collisions deterministically before falling back to the layered view.
    for (let pass=0;pass<20;pass++) {
      let moved=false;
      for (const [i,p] of reserved.entries()) for (const q of reserved.slice(0,i)) {
        const dx=(p.x-q.x)*width/100, dy=p.y-q.y;
        if (Math.max(Math.abs(dx),Math.abs(dy))>=clearance) continue;
        moved=true;
        const horizontal=Math.abs(dx)>Math.abs(dy);
        const gap=horizontal ? dx : dy;
        const push=(Math.sign(gap)||1)*(clearance+1-Math.abs(gap))/2;
        const shift=(v:Spot,amount:number)=>{
          if (horizontal) v.x=Math.min(50+radius,Math.max(50-radius,v.x+amount*100/width));
          else v.y=Math.min(height-29,Math.max(29,v.y+amount));
        };
        shift(p,push);shift(q,-push);
      }
      if (!moved) break;
    }
    // Keep the entire rectangular hit areas clear, including diagonal pairs.
    const fits=reserved.every((point,i)=>reserved.slice(0,i).every(other=>
      Math.abs(point.x-other.x)*width/100>=clearance || Math.abs(point.y-other.y)>=clearance));
    if (fits) return {position,height};
  }

  // When even the collision-resolved rings cannot fit, read from
  // top to bottom. Keep shared citations in one centered tier.
  const columns=Math.max(1,Math.floor((width-10)/56));
  let y=32;
  const tier=(points:Point[])=>{
    for(let from=0;from<points.length;from+=columns){
      const row=points.slice(from,from+columns);
      const spread=Math.min(width-64,Math.max(0,row.length-1)*135);
      row.forEach((node,i)=>place(node,50+(row.length===1 ? 0 : (i/(row.length-1)-.5)*100*spread/width),y));
      y+=60;
    }
    y+=12;
  };
  if(many)tier(['field']);
  tier(goals);
  const findings=goals.flatMap(g=>g.insights);
  tier(findings);
  const index=new Map(findings.map((f,i)=>[f,i]));
  const center=(n:RecordNode)=>n.citations.reduce((sum,c)=>sum+(index.get(c.item)??0),0)/n.citations.length;
  tier([...records].sort((a,b)=>center(a)-center(b)));
  return {position,height:y-40};
}
