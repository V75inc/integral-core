import type { App } from '../types';

// Use the Field root glyph for Synergy itself. The manifest registry resolves
// "target" to the same Lucide component. Map, source and action icons stay semantic.
export { Target as SynergyIcon } from 'lucide-react';
export const SYNERGY_PACKAGE = 'synergy-observer';

export function packageIcon(slug?: string) {
  return slug === SYNERGY_PACKAGE ? 'target' : undefined;
}

// A display fallback only. Never infer identity from an editable name, rewrite
// the saved icon, or change what the viewer is authorized to see.
export function appDefaultIcon(app?: App | null) {
  if (app?.installed_package_slug !== app?.source_operational_model_slug) return undefined;
  return packageIcon(app?.installed_package_slug);
}

export function appDisplayIcon(app?: App | null) {
  return app?.icon || appDefaultIcon(app);
}
