import { SynergyIcon } from '../../lib/synergyIdentity';
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { MapPin } from 'lucide-react';
import { Text } from '../../ui';
import { EntryBrief } from './InsightBrief';
import { InsightOutcome, InsightTools } from './InsightEvidence';
import { pairKey } from './fieldHome';
import type { Suggestion } from './Synergy';
import './InsightListItem.css';

type Props = {
  item: Suggestion;
  outcome?: string;
  summary: string;
  query: string;
  initiallyOpen: boolean;
  showOnMap: () => void;
  children: ReactNode;
};

export function InsightListItem({ item, outcome, summary, query, initiallyOpen, showOnMap, children }: Props) {
  const id = useId();
  const controls = id + '-evidence';
  const pair = pairKey(item);
  const title = item.resource || item.requestTitle || 'Suggested connection';
  const opening = useRef(false);
  const detail = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  // Reveal a search hit in a source or a check, even when its term isn't
  // in the summary. The reader can still collapse just this result.
  const visible = (title + ' ' + summary).toLowerCase();
  const matchesDetail = query.split(/\s+/).some(term => !visible.includes(term));
  const [choice, setChoice] = useState(() => initiallyOpen ? { query, open: true } : undefined);
  const open = choice?.query === query ? choice.open : matchesDetail;
  // Reveal the beginning of the evidence on an explicit expansion. Searching,
  // restoring focus and background refreshes should never move either pane.
  useLayoutEffect(() => {
    if (!opening.current) return;
    opening.current = false;
    const body = detail.current;
    if (!open || !body || !trigger.current) return;
    const panel = body.closest<HTMLElement>('[data-layout="hybrid"] .sf-companion');
    const bounds = panel?.getBoundingClientRect();
    const bottom = Math.min(window.innerHeight, bounds?.bottom ?? Infinity);
    const rect = body.getBoundingClientRect();
    const room = trigger.current.getBoundingClientRect().top - (bounds?.top ?? 0);
    const top = Math.min(room, Math.min(rect.top + 180, rect.bottom) + 12 - bottom);
    if (top > 0) (panel ?? window).scrollBy({top, behavior: 'instant'});
  }, [open]);
  return <article className="sf-detail sf-list-insight" data-pair={pair} data-open={open}
    aria-labelledby={id} onKeyDown={event => {
      if (event.key === 'Escape' && open && !event.defaultPrevented) {
        event.preventDefault();
        setChoice({ query, open: false });
        trigger.current?.focus();
      }
    }}>
    <div className="sf-list-title">
      <Text as="h3" id={id} variant="heading-sm" weight="semibold">
        <SynergyIcon size={18} aria-hidden />{title}
      </Text>
      {outcome && item.goalIndex !== undefined &&
        <Text variant="body-sm" tone="muted" numeric>Outcome {item.goalIndex + 1}</Text>}
    </div>
    <EntryBrief text={summary} pair={pair} announce={false} />
    <InsightTools controls={controls} open={open} describedBy={id} trigger={trigger}
      onToggle={() => {
        opening.current = !open;
        setChoice({ query, open: !open });
      }}>
      <button type="button" onClick={showOnMap} aria-describedby={id}>
        <Text variant="subtitle" tone="inherit" weight="medium">Show on map</Text>
        <MapPin size={15} aria-hidden />
      </button>
    </InsightTools>
    <div ref={detail} hidden={!open} id={controls}>
      {open && <>
        {outcome && <InsightOutcome title={outcome} />}
        {children}
      </>}
    </div>
  </article>;
}
