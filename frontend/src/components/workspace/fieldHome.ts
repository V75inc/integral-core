import type { App } from '../../types';

// Route only the installed package. Names are editable and confer no authority.
// The feature projection checks the viewer, current grant and both sources.
export function hasSynergyField(app: App | null) {
  return app?.installed_package_slug === 'synergy-observer'
    && app.source_operational_model_slug === app.installed_package_slug
    && app.lifecycle_state === 'active';
}

export const pairKey = (item: { request: string; offer: string }) => JSON.stringify([item.request, item.offer]);
