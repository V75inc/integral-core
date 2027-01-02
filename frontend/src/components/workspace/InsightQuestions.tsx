import { useState } from 'react';
import { MessageCircle } from 'lucide-react';
import { counterpoint, observation, openQuestion } from './insightVoice';
import type { Suggestion } from './Synergy';

// A read-only conversation with the current review. No text is sent to a
// model, stored in history or retained after the projection is withdrawn.
export function InsightQuestions({item,goal}:{item:Suggestion;goal:string}) {
  const [question,setQuestion]=useState<string>();
  const doubt=openQuestion(item);
  const answers=[
    {name:'How does this help?', detail:['I flagged this because you’re working toward “'+goal.replace(/\.$/,'')+'”.',observation(item)]},
    {name:'What supports this?', detail:item.evidence?.map((text,i)=>(i?item.offerTitle:item.requestTitle)+' · “'+text+'”')},
    {name:'What might change this?', detail:[doubt,counterpoint(item)]},
    {name:'What should I check next?', detail:[item.nextDecision]},
  ].filter(answer=>answer.detail?.some(Boolean));
  const current=answers.find(answer=>answer.name===question);
  return <details className="sf-questions" onToggle={e=>{if (!e.currentTarget.open)setQuestion(undefined)}}>
    <summary><MessageCircle size={16} aria-hidden />Ask about this insight</summary>
    <p>I’m drawing only on this review. Nothing is sent.</p>
    <div role="group" aria-label="Questions about this insight">
      {answers.map(({name})=><button type="button" key={name} aria-pressed={name===question}
        onClick={e=>{
          setQuestion(name);
          const container=e.currentTarget.closest('details');
          requestAnimationFrame(()=>container?.querySelector('[role=status]')?.scrollIntoView?.({block:'nearest'}));
        }}>{name}</button>)}
    </div>
    <div role="status" aria-live="polite">{current?.detail?.map((text,i)=>text && <p key={i}>{text}</p>)}</div>
  </details>;
}
