import { describe, expect, it } from 'vitest';
import { Sparkles, Target } from 'lucide-react';
import type { App } from '../types';
import { knownManifestIcon } from './manifestLucideIcon';
import { appDisplayIcon, packageIcon, SynergyIcon } from './synergyIdentity';

const installed: App = {
  id: 'w', name: 'Renamed', installed_package_slug: 'synergy-observer',
  source_operational_model_slug: 'synergy-observer', lifecycle_state: 'active',
};

describe('Synergy identity', () => {
  it('uses the exact Field bullseye in app lists and package cards', () => {
    expect(SynergyIcon).toBe(Target);
    expect(knownManifestIcon(appDisplayIcon(installed))).toBe(SynergyIcon);
    expect(knownManifestIcon(packageIcon('synergy-observer'))).toBe(SynergyIcon);
    expect(appDisplayIcon({ ...installed, lifecycle_state: 'paused' })).toBe('target');
  });

  it('keeps owner artwork and other apps independent of display names', () => {
    const icon = 'data:image/png;base64,AAAA';
    expect(appDisplayIcon({ ...installed, icon })).toBe(icon);
    expect(appDisplayIcon({ id: 'other', name: 'Synergy' })).toBeUndefined();
    expect(appDisplayIcon({ ...installed, installed_package_slug: 'other' })).toBeUndefined();
    expect(knownManifestIcon(appDisplayIcon({ id: 'a', name: 'Assistant', icon: 'sparkles' }))).toBe(Sparkles);
  });
});
