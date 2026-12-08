import axios from 'axios';
import { afterEach, expect, it, vi } from 'vitest';
import { clearTokens, currentAccessCredential, getAccessToken, getRefreshToken, hasRefreshCredential, restoreBrowserAccess, setTokens } from './session';

afterEach(() => { clearTokens(); localStorage.clear(); vi.restoreAllMocks(); });

it('keeps a negotiated browser access token in memory and persists only the session handle', () => {
  const handle = 'a'.repeat(32);
  setTokens({ browser_session: handle, browser_renewable: true, access_token: 'fixture-access', expires_in: 600 });
  expect(getAccessToken()).toBe('fixture-access');
  expect(hasRefreshCredential()).toBe(true);
  expect(getRefreshToken()).toBeNull();
  expect(localStorage.getItem('t75_token')).toBeNull();
  expect(localStorage.getItem('t75_refresh_token')).toBeNull();
  localStorage.setItem('integral.browser-session', 'b'.repeat(32));
  expect(currentAccessCredential()).toBeNull();
});

it('retires legacy persistent browser credentials on upgrade', async () => {
  localStorage.setItem('t75_token', 'old-fixture');
  localStorage.setItem('t75_refresh_token', 'old-refresh');
  await restoreBrowserAccess();
  expect(localStorage.getItem('t75_token')).toBeNull();
  expect(localStorage.getItem('t75_refresh_token')).toBeNull();
});

it('restores a cold tab with one cookie exchange and leaves the bearer in memory', async () => {
  const handle = 'a'.repeat(32);
  localStorage.setItem('integral.browser-session', handle);
  localStorage.setItem('integral.browser-renewable', '1');
  localStorage.setItem('t75_token_expires_at', String(Date.now() + 600_000));
  localStorage.setItem('t75_last_activity_at', String(Date.now()));
  const post = vi.spyOn(axios, 'post').mockResolvedValue({
    data: { browser_session: handle, browser_renewable: true, access_token: 'tab-fixture', expires_in: 600 },
  });
  expect(await restoreBrowserAccess()).toBe('tab-fixture');
  expect(await restoreBrowserAccess()).toBe('tab-fixture');
  expect(post).toHaveBeenCalledTimes(1);
  expect(post).toHaveBeenCalledWith(expect.stringMatching(/auth\/refresh$/), {}, expect.objectContaining({
    withCredentials: true,
    headers: { 'X-Integral-Browser-Session': handle },
  }));
  expect(localStorage.getItem('t75_token')).toBeNull();
});
