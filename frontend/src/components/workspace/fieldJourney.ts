// Per-tab navigation only. A route holds an opaque return key, never an
// excerpt or an answer. Every selection must resolve in a fresh projection.
import type { Focus } from './SynergyField';
type Stop = { workspace:string; app:string; focus?:Focus; lens?:number; inspecting:boolean; list:boolean;
  reader?:{ viewer:string; modal:boolean; expanded:boolean; anchor:string; scroll:number };
  expandedPairs?:string[]; entry?:string; cluster?:string; top:number; aside:number; source?:string; search?:string };
const stops = new Map<string,Stop>();
export function rememberField(key:string, stop:Stop) {
  stops.delete(key);
  if (stops.size>=8) stops.delete(stops.keys().next().value!);
  stops.set(key,stop);
}
export function fieldStop(key:unknown, workspace:string, app?:string) {
  const stop=typeof key==='string' ? stops.get(key) : undefined;
  return stop && stop.workspace===workspace && (!app || stop.app===app) ? stop : undefined;
}
export function fromField(key:unknown,path:string) {
  return typeof key==='string' && stops.get(key)?.source===path;
}

// Keep the entry's route separate from the Feed's own Field position.
// Store only navigation coordinates and IDs, never the Entry or derived text.
export const entryStopKey = (route: string) => 'entry:' + route;
export function entryStop(route: string, workspace: string, viewer?: string) {
  const stop = fieldStop(entryStopKey(route), workspace);
  return viewer && stop?.reader?.viewer === viewer ? stop : undefined;
}

export function clearEntryStop(route: string) {
  stops.delete(entryStopKey(route));
}

// Remember identifiers only. Disclosure content always comes from the
// current authorized projection, including on Back after an access change.
export function expandedPairs(root: HTMLElement | null | undefined) {
  return Array.from(root?.querySelectorAll<HTMLElement>('.sf-list-insight[data-open="true"]') ?? [],
    row => row.dataset.pair!);
}
