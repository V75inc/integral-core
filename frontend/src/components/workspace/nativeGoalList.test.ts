import { describe, expect, it } from 'vitest';
import type { EntryTypeNode, Track } from '../../types';
import { goalListCount, goalListStatus, isNativeGoalTrack } from './nativeGoalList';

const track = {
  title: 'Goals', required_entry_type_id: 'goal-type',
  app: { installed_package_slug: 'synergy-observer', source_operational_model_slug: 'synergy-observer', lifecycle_state: 'active' },
} as Track;
const types = (stage: string) => [{
  id: 'goal-type', name: 'Goal',
  form_schema: { fields: [{ key: 'stage', name: 'Status', type: 'select', enum: ['Draft', stage] }] },
}] as EntryTypeNode[];

describe('native goal list', () => {
  it('requires the bound native lifecycle rather than a title, membership, or note schema', () => {
    expect(isNativeGoalTrack({ ...track, title: 'Targets' }, types('Active'))).toBe(true);
    expect(isNativeGoalTrack({ ...track, app: undefined }, types('Active'))).toBe(false);
    expect(isNativeGoalTrack({ ...track, required_entry_type_id: 'other' }, types('Active'))).toBe(false);
    expect(isNativeGoalTrack(track, types('Ready'))).toBe(false);
  });

  it('defaults to active and reports the actual scope, including empty states', () => {
    expect(goalListStatus(null)).toBe('Active');
    expect(goalListStatus('other')).toBe('Active');
    expect(goalListCount(3, goalListStatus('Active'))).toBe('3 active outcomes');
    expect(goalListCount(1, goalListStatus('Draft'))).toBe('1 draft outcome');
    expect(goalListCount(0, goalListStatus('Paused'))).toBe('0 paused outcomes');
    expect(goalListCount(4, goalListStatus('All'))).toBe('4 outcomes');
  });
});
