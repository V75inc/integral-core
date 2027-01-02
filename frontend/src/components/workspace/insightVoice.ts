import type { Suggestion } from './Synergy';

export function observation(item: Suggestion) {
  if (item.purpose !== 'discover.v1') return item.why;
  // Older reviews sometimes had to fall back to two exact observations.
  // Change the introduction only. Never paraphrase a quoted fragment.
  const reason = item.why.replace(/^Synergy AI · /, '').trim()
    .replace(/^I’d compare these observations together — “/, 'Two details caught my eye — “');
  return item.historical ? 'From an earlier review · ' + reason : reason;
}

function sentence(text: string) {
  return /[.!?…][”"]?$/.test(text) ? text : text + '.';
}

export function openQuestion(item: Suggestion) {
  const text = item.uncertainty?.trim();
  if (!text) return '';
  return sentence(item.purpose === 'discover.v1'
    ? text.replace(/^whether\s+/i, 'I’d check whether ')
    : text);
}

export function counterpoint(item: Suggestion) {
  const text = item.countercheck;
  return item.purpose === 'discover.v1' && text?.startsWith('If ')
    ? text.replace(/, the lead weakens\.$/, ', I’d give this less weight.')
    : text;
}

export function insightBrief(item: Suggestion) {
  const reason = observation(item).trim();
  const uncertainty = item.uncertainty?.trim();
  const question = uncertainty && !reason.toLowerCase().includes(uncertainty.toLowerCase())
    ? openQuestion(item) : '';
  // Only collapse the exact two-quote fallback when the review supplies
  // a check. A distinct explanation or historical qualifier must survive.
  const [first, second] = item.evidence ?? [];
  if (item.purpose === 'discover.v1' && !item.historical && first && second &&
      /^I[’']d check\b/i.test(question) &&
      reason === `Two details caught my eye — “${first}” and “${second}”.`) {
    return { summary: question, question: '' };
  }
  return { summary: reason, question };
}

export function insightText(item: Suggestion) {
  const { summary, question } = insightBrief(item);
  return question ? sentence(summary) + ' ' + question : summary;
}
