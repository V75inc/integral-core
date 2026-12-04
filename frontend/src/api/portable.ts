import apiClient from './client';
import { unwrapApiDataEnvelope, toArr } from './helpers';

export type ResourceKind = 'app' | 'track';
export type ExportMode = 'configuration' | 'full';
export type PackageSummary = { slug: string; version?: string; installs_package?: boolean };
export type AdmittedPackage = {
  id: string; slug: string; name: string; version: string; fingerprint: string;
  bundle_exists: boolean; signature_verified: boolean; signature_reason: string;
  admitted_unsigned: boolean; admitted_by: string; admitted_at: string;
  installed_apps: Array<{id: string; name: string}>;
  dependent_models: Array<{id: string; name: string; version: string}>;
  can_remove: boolean; block_reason: string;
};
export type MissingPackage = {
  slug: string; version?: string; fingerprint?: string;
  ships_python?: boolean; has_signature?: boolean; requires_unsigned_flag?: boolean;
  message?: string;
};
export type PackageRestore = {
  ready: boolean; message?: string; missing?: MissingPackage[];
  can_admit?: boolean; requires_unsigned_flag?: boolean;
};
export type TransferSummary = {
  kind: ResourceKind; mode: ExportMode; names: string[];
  apps: number; tracks: number; entries: number; attachments: number;
  resource_ids?: string[];
  package?: PackageSummary;
  packages?: PackageSummary[];
  package_restore?: PackageRestore;
  skipped_entries?: string[];
  skipped_entry_count?: number;
};

export const portableApi = {
  list: async (kind: ResourceKind, cursor?: string, appId?: string) => {
    const { data } = await apiClient.get(kind === 'app' ? '/apps' : '/tracks', {
      params: { limit: 50, cursor, include_nav_hidden: true, ...(appId ? { app_id: appId } : {}) },
    });
    const inner = unwrapApiDataEnvelope(data);
    return {
      items: (toArr(inner) as Array<{ id: string; name?: string; title?: string }>),
      cursor: inner.has_more && typeof inner.next_cursor === 'string' ? inner.next_cursor : undefined,
    };
  },
  export: async (kind: ResourceKind, ids: string[], mode: ExportMode) => {
    const { data } = await apiClient.post('/portable/export', { kind, ids, mode }, { responseType: 'blob', timeout: 120000 });
    return data as Blob;
  },
  exportAvailableAppData: async (ids: string[]) => {
    const response = await apiClient.post('/portable/export', {
      kind: 'app', ids, mode: 'full', allow_incomplete: true,
    }, { responseType: 'blob', timeout: 120000 });
    const omittedCount = Number(response.headers['x-integral-skipped-entry-count']);
    if (!Number.isSafeInteger(omittedCount) || omittedCount < 0) {
      throw new Error('The server did not confirm how many records were omitted.');
    }
    return { blob: response.data as Blob, omittedCount };
  },
  preview: async (file: File): Promise<TransferSummary> => {
    const { data } = await apiClient.post('/portable/preview', file, { headers: { 'Content-Type': 'application/zip' }, timeout: 120000 });
    return unwrapApiDataEnvelope(data) as TransferSummary;
  },
  import: async (file: File, appId: string | undefined, includeData: boolean): Promise<TransferSummary> => {
    const { data } = await apiClient.post('/portable/import', file, {
      params: { ...(appId ? { app_id: appId } : {}), include_data: includeData }, headers: { 'Content-Type': 'application/zip' }, timeout: 120000,
    });
    return unwrapApiDataEnvelope(data) as TransferSummary;
  },
  admit: async (file: File, packageSlugs: string[]): Promise<{ ok: boolean; admitted: Array<{ slug: string; version?: string; admitted_unsigned?: boolean }> }> => {
    const params = new URLSearchParams({ confirm_executable_code: 'true' });
    packageSlugs.forEach(slug => params.append('package_slug', slug));
    const { data } = await apiClient.post(`/portable/admit-packages?${params.toString()}`, file, {
      headers: { 'Content-Type': 'application/zip' }, timeout: 120000,
    });
    return unwrapApiDataEnvelope(data) as { ok: boolean; admitted: Array<{ slug: string; version?: string; admitted_unsigned?: boolean }> };
  },
  admittedPackages: async (): Promise<AdmittedPackage[]> => {
    const { data } = await apiClient.get('/portable/admitted-packages');
    return (unwrapApiDataEnvelope(data) as { packages: AdmittedPackage[] }).packages;
  },
};
