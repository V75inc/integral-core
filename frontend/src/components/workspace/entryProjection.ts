import { createContext } from 'react';
import type { useSynergyField } from './Synergy';

// A Feed dialog observes its parent's current, unfiltered projection. In
// particular an empty value while checking access must not start a second poll.
export type EntryProjection = {
  workspace: string;
  viewer?: string;
  app?: string;
  data: ReturnType<typeof useSynergyField>['data'];
  selected?: string;
};
export const EntryProjectionContext = createContext<EntryProjection | null>(null);
