import type { EntryTypeNode, Track } from '../../types';
import { hasSynergyField } from './fieldHome';

// Use the installed type and its lifecycle. A track named "Goals" and
// older, note-based installations must keep their ordinary list behaviour.
export function isNativeGoalTrack(track: Track | undefined, types: EntryTypeNode[]) {
  const type = track?.required_entry_type_id;
  return Boolean(type && hasSynergyField(track?.app ?? null) &&
    types.find(t => t.id === type)?.form_schema?.fields?.some(
      f => f.key === 'stage' && f.type === 'select' && f.enum?.includes('Active')
    ));
}

export const goalStatuses = ['Active', 'Draft', 'Paused', 'Retired', 'All'] as const;
export const goalStatusOptions = goalStatuses.map(value => ({
  value, label: value === 'All' ? 'All outcomes' : value,
}));

export function goalListStatus(value: unknown) {
  return goalStatuses.find(stage => stage === value) ?? 'Active';
}

export function goalListCount(count: number | undefined, status: string) {
  if (count === undefined) return '…';
  const qualifier = status === 'All' ? '' : status.toLowerCase() + ' ';
  return `${count} ${qualifier}${count === 1 ? 'outcome' : 'outcomes'}`;
}
