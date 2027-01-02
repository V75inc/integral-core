import { SynergyIcon } from '../../lib/synergyIdentity';
import { useLayoutEffect, useRef } from 'react';
import { ChevronDown } from 'lucide-react';

type Props = {
  text: string;
  pair: string;
  controls: string;
  outside?: boolean;
  expanded: boolean;
  toggle: () => void;
};

// A visual reading effect on an already checked result. Keep one stable
// accessible name, reserve all lines immediately and never buffer old prose.
function useInsightReveal<T extends HTMLElement>(pair: string, text: string) {
  const node = useRef<T>(null);
  const stop = useRef<() => void>(() => {});
  // Replay on each load, including a return to a previous selection. Expanding
  // sources and revalidating an unchanged insight must not restart the animation.
  useLayoutEffect(() => {
    const button = node.current;
    if (!button || !button.animate || !window.matchMedia) return;
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    if (motion.matches) return;
    const words = button.querySelectorAll<HTMLElement>('.sf-words > span');
    if (!words.length) return;
    const runs: Animation[] = [];
    let observer: IntersectionObserver | undefined;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      observer?.disconnect();
      for (const animation of runs) animation.cancel();
      runs.length = 0;
      button.removeAttribute('data-waiting');
      button.removeAttribute('data-revealing');
      motion.removeEventListener('change', finish);
    };
    const start = () => {
      // Ignore observations queued for a previous selection or an interrupted reveal.
      if (finished || runs.length) return;
      observer?.disconnect();
      button.removeAttribute('data-waiting');
      if (!button.isConnected || motion.matches) return finish();
      button.setAttribute('data-revealing', '');
      // Read as short bursts. Long reviews stay under two seconds.
      const pace = Math.min(62, 1650 / words.length);
      words.forEach((word, i) => {
        runs.push(word.animate([{ opacity: 0 }, { opacity: 1 }], {
          duration: 145, delay: i * pace, easing: 'ease-out', fill: 'backwards',
        }));
      });
      runs[runs.length - 1].onfinish = finish;
    };
    stop.current = finish;
    motion.addEventListener('change', finish);
    // Wait for a brief below the fold. Observation happens before paint
    // when already in view, including inside the independently scrolling Field.
    const bounds = button.getBoundingClientRect();
    const pane = button.closest('.sf-companion')?.getBoundingClientRect();
    if (typeof IntersectionObserver !== 'undefined' &&
        bounds.top >= Math.min(window.innerHeight, pane?.bottom ?? Infinity)) {
      button.setAttribute('data-waiting', '');
      observer = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) start(); });
      observer.observe(button);
    } else start();
    return () => { stop.current = () => {}; finish(); };
  }, [pair, text]);

  return { node, finish: () => stop.current() };
}

function words(text: string) {
  return <span className="sf-words">{typeof Element !== 'undefined' && typeof Element.prototype.animate === 'function'
        ? text.split(/(\s+)/).map((part, i) => i % 2 ? part : <span key={i}>{part}</span>)
        : text}</span>;
}

export function EntryBrief({text, pair, announce = true}: Pick<Props, 'text' | 'pair'> & {announce?:boolean}) {
  const {node} = useInsightReveal<HTMLParagraphElement>(pair, text);
  return <p ref={node} className="sf-insight" aria-live={announce ? 'polite' : undefined} aria-atomic={announce || undefined}>
    {words(text)}
  </p>;
}

export function InsightBrief({ text, pair, controls, outside, expanded, toggle }: Props) {
  const {node, finish} = useInsightReveal<HTMLButtonElement>(pair, text);
  const label = expanded ? 'Hide evidence' : 'View evidence';
  return <button ref={node} className="sf-insight" type="button" aria-controls={controls}
    aria-expanded={expanded} aria-label={'Suggested connection. ' + text + ' ' + label + (outside ? '. Two sources outside this feed.' : '. Two sources.')}
    onFocus={finish} onClick={() => { finish(); toggle(); }}>
    <SynergyIcon size={17} aria-hidden />
    <span aria-hidden="true">
      {words(text)}
      <span className="sf-citations">{label}{outside && ' outside this feed'} <ChevronDown size={15} /></span>
    </span>
  </button>;
}
