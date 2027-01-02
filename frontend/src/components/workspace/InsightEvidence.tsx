import { useId, type MouseEventHandler, type ReactNode, type Ref } from 'react';
import { ArrowUpRight, ChevronDown, Target } from 'lucide-react';
import { Link, type LinkProps } from 'react-router-dom';
import { Text } from '../../ui';
import type { Suggestion } from './Synergy';
import './InsightEvidence.css';

type Part = 'request' | 'offer';
type Navigation = Pick<LinkProps, 'onClick' | 'state'> & { 'data-anchor'?: string; 'data-exit'?: Part };

export function InsightTools({ controls, open, onToggle, describedBy, trigger, children }: {
  controls: string;
  open: boolean;
  onToggle: MouseEventHandler<HTMLButtonElement>;
  describedBy?: string;
  trigger?: Ref<HTMLButtonElement>;
  children: ReactNode;
}) {
  return <div className="insight-tools">
    <button type="button" ref={trigger} aria-controls={controls} aria-expanded={open}
      aria-describedby={describedBy} onClick={onToggle}>
      <Text variant="subtitle" tone="inherit" weight="medium">{open ? 'Hide evidence' : 'View evidence'}</Text>
      <ChevronDown size={15} aria-hidden />
    </button>
    {children}
  </div>;
}

export function InsightOutcome({ title, number, children }:
  { title: string; number?: number; children?: ReactNode }) {
  return <span className="insight-outcome" aria-live={number === undefined ? undefined : 'polite'}>
    {number === undefined ? <Target size={16} aria-hidden /> : <span className="sf-number" aria-hidden>{number}</span>}
    <span>
      <Text as="span" variant="body-sm" tone="muted" weight="medium">
        Outcome{number !== undefined && <span className="sr-only"> {number}</span>}
      </Text>
      <Text as="span" variant="body" tone="inherit" weight={number === undefined ? 'normal' : 'semibold'}>{title}</Text>
      {children}
    </span>
  </span>;
}

// The entry puts its own excerpt first. The Field preserves projection order
// and both links. Paths and quotes always come from the same source pair.
export function InsightSources({ item, current, selected, navigation }: {
  item: Suggestion;
  current?: Part;
  selected?: string;
  navigation: (part: Part) => Navigation;
}) {
  const id = useId();
  const order: Part[] = current === 'offer' ? ['offer', 'request'] : ['request', 'offer'];
  return <ul className="insight-sources" aria-label="Cited entries">
    {order.map(part => {
      const quote = item.evidence?.[part === 'request' ? 0 : 1];
      const name = part === 'request' ? item.requestTitle : item.offerTitle;
      const source = id + '-' + part;
      if (part === current) return quote ? <li key={part}>
        <Text as="p" variant="subtitle" tone="muted" weight="medium">This entry</Text>
        <Text as="blockquote" variant="subtitle" tone="muted">“{quote}”</Text>
      </li> : null;
      return <li key={part}>
        <Link {...navigation(part)} to={item[part]} className={selected === part ? 'sf-chosen' : undefined}
          aria-current={selected === part || undefined} aria-labelledby={source}
          aria-describedby={quote ? source + '-excerpt' : undefined}>
          <Text as="span" id={source} variant="subtitle" tone="inherit" weight="medium">
            {name || 'Related entry'}<ArrowUpRight size={15} aria-hidden />
          </Text>
          {quote && <Text as="blockquote" id={source + '-excerpt'} variant="subtitle" tone="muted">“{quote}”</Text>}
        </Link>
      </li>;
    })}
  </ul>;
}
