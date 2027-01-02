import { SYNERGY_PACKAGE } from '../../lib/synergyIdentity';
import type { App } from '../../types';

// Route only the installed package. Names are editable and confer no authority.
// The feature projection checks the viewer, current grant and both sources.
export function hasSynergyField(app: App | null) {
  return app?.installed_package_slug === SYNERGY_PACKAGE
    && app.source_operational_model_slug === app.installed_package_slug
    && app.lifecycle_state === 'active';
}

// A pair can inform two different goals. Do not collapse their selections.
export const pairKey = (item: { request: string; offer: string; goalIndex?: number; outcomeId?:string }) =>
  JSON.stringify(item.goalIndex === undefined ? [item.request, item.offer] : [item.request, item.offer, item.outcomeId??item.goalIndex]);
