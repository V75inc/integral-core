import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { App } from '../../types';
import { useFeedField } from '../feed/FeedField';
import { SynergyField } from './SynergyField';

const get = vi.hoisted(() => vi.fn());
vi.mock('../../api/client', () => ({ default: { get } }));

const app = {
  id: 'app', workspace_id: 'ws', installed_package_slug: 'synergy-observer',
  source_operational_model_slug: 'synergy-observer', lifecycle_state: 'active',
} as App;
const key = 'integral:feed-layout:reader:ws';

function pending() {
  let resolve!: (result: { data: { enabled: boolean } }) => void;
  const promise = new Promise<{ data: { enabled: boolean } }>(done => { resolve = done; });
  get.mockImplementation((path: string) => path.endsWith('?edit=true') ? Promise.resolve({}) : promise);
  return (enabled = true) => act(async () => { resolve({ data: { enabled } }); });
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  localStorage.removeItem(key);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  get.mockReset();
});

describe('Field loading', () => {
  it('never extends visibility past the original deadline for a slow projection', async () => {
    vi.useFakeTimers();
    const finish=pending();
    render(<MemoryRouter><SynergyField id="ws" appId="app" /></MemoryRouter>);
    expect(get).toHaveBeenCalledWith(expect.stringMatching(/synergy$/),expect.objectContaining({timeout:8000}));
    const start=performance.now();
    await act(async()=>{await vi.advanceTimersByTimeAsync(7000);});
    const now=vi.spyOn(performance,'now').mockReturnValue(start+7000);
    await finish();
    expect(screen.getByText(/No suggested connections/)).toBeVisible();
    pending();
    await act(async()=>{await vi.advanceTimersByTimeAsync(3010);});
    expect(screen.queryByText(/No suggested connections/)).toBeNull();
    expect(screen.getByRole('status')).toHaveTextContent('Loading Field');
    now.mockRestore();
  });

  it('distinguishes loading, an empty result and an unavailable Field without flashing on a poll', async () => {
    vi.useFakeTimers();
    const finish = pending();
    render(<MemoryRouter><SynergyField id="ws" appId="app" /></MemoryRouter>);
    expect(screen.getByRole('status')).toHaveTextContent('Loading Field');
    expect(screen.queryByText(/No suggested/)).toBeNull();
    await finish();
    expect(screen.getByRole('status')).toHaveTextContent('No suggested connections');
    const refresh = pending();
    await act(async () => { await vi.advanceTimersByTimeAsync(4000); });
    expect(screen.getByRole('status')).toHaveTextContent('No suggested connections');
    await refresh(false);
    expect(screen.getByRole('status')).toHaveTextContent('Start with an outcome');
    get.mockRejectedValue({ response: { status: 403 } });
    await act(async () => { fireEvent(window, new Event('focus')); });
    expect(screen.getByRole('status')).toHaveTextContent('unavailable for this account');
    expect(screen.queryByText('Loading Field…')).toBeNull();
    const retry = pending();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByRole('status')).toHaveTextContent('Loading Field');
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
    await retry();
    expect(screen.getByRole('status')).toHaveTextContent('No suggested connections');
  });

  it.each([
    ['hybrid', 1050, 'hybrid'], ['hybrid', 390, 'feed'],
    ['feed', 1050, 'feed'], ['field', 320, 'field'],
  ])('reserves only the visible pane for %s at %i', async (preference, width, mode) => {
    const root = document.createElement('div');
    Object.defineProperty(root, 'clientWidth', { value: width });
    localStorage.setItem(key, String(preference));
    const finish = pending();
    const { result } = renderHook(
      () => useFeedField(root, [app], 'ws', 'reader', [], false),
      { wrapper: MemoryRouter }
    );
    expect(result.current.mode).toBe(mode);
    expect(result.current.modes).toBeFalsy();
    expect(result.current.rowProps('item')).toEqual({});
    const pane = render(<MemoryRouter>{result.current.field}</MemoryRouter>);
    expect(!!screen.queryByText('Loading Field…')).toBe(mode !== 'feed');
    await finish(false);
    pane.rerender(<MemoryRouter>{result.current.field}</MemoryRouter>);
    expect(screen.queryByRole('status')).toBeNull();
    expect(result.current.hasLayout).toBe(false);
    expect(result.current.mode).toBe('feed');
  });

  it('does not hint at a Field for an uninstalled workspace', () => {
    const { result } = renderHook(() => useFeedField(null, [app], 'other', 'reader', [], false),
      { wrapper: MemoryRouter });
    expect(result.current.hasLayout).toBe(false);
    expect(get).not.toHaveBeenCalled();
  });
});
