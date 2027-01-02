import { cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useReadingRail } from '../useReadingRail';

const originalHitTest = Object.getOwnPropertyDescriptor(document, 'elementFromPoint');

afterEach(() => {
  cleanup();
  document.body.replaceChildren();
  if (originalHitTest) Object.defineProperty(document, 'elementFromPoint', originalHitTest);
  else Reflect.deleteProperty(document, 'elementFromPoint');
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

function setup() {
  vi.useFakeTimers();
  vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });
  vi.stubGlobal('innerHeight', 550);
  vi.stubGlobal('scrollY', 0);
  vi.spyOn(document.documentElement, 'scrollHeight', 'get').mockReturnValue(550);
  const root = document.body.appendChild(document.createElement('section'));
  const entries = ['offer', 'need', 'goal'].map(id => ({ id }));
  const rows = entries.map(({ id }, index) => {
    const row = root.appendChild(document.createElement('article'));
    row.dataset.feedRow = id;
    row.innerHTML = '<div data-entry-dot></div><div data-entry-intro><h3>Title</h3></div>';
    function box(height: number) {
      return new DOMRect(400, 80 + index * 150 - window.scrollY, 300, height);
    }
    row.getBoundingClientRect = () => box(150);
    row.querySelectorAll('*').forEach(child => { child.getBoundingClientRect = () => box(48); });
    return row;
  });
  const hit = vi.fn((_x: number, y: number): Element | undefined => rows.find(row => {
    const box = row.getBoundingClientRect();
    return y >= box.top && y < box.bottom;
  }));
  Object.defineProperty(document, 'elementFromPoint', { configurable: true, value: hit });
  const read = vi.fn();
  const { result } = renderHook(() => useReadingRail(root, true, entries, read));
  const sync = () => vi.advanceTimersByTime(20);
  const hover = (x: number, y: number) => {
    const move = new MouseEvent('pointermove', { clientX: x, clientY: y });
    window.dispatchEvent(Object.assign(move, { pointerType: 'mouse', isPrimary: true }));
    sync();
  };
  const wheel = (x: number, y: number) => {
    window.dispatchEvent(new WheelEvent('wheel', { clientX: x, clientY: y }));
    sync();
  };
  const scroll = (y: number) => {
    vi.stubGlobal('scrollY', y);
    window.dispatchEvent(new Event('scroll'));
    sync();
  };
  return { rows, read, hover, wheel, scroll, hit, follow: result.current, sync };
}

it('can select every row without scrolling and hold the selection while inspecting the Field', () => {
  const { rows, read, hover, hit, follow, sync } = setup();
  expect(read).toHaveBeenLastCalledWith('offer');
  hover(510, 240);
  expect(read).toHaveBeenLastCalledWith('need');
  hover(510, 430);
  expect(read).toHaveBeenLastCalledWith('goal');
  expect(rows.filter(row => row.hasAttribute('data-reading'))).toEqual([rows[2]]);
  expect(rows[2].style.getPropertyValue('--read-height')).toBe('48px');
  hover(40, 190);
  expect(read).toHaveBeenLastCalledWith('goal');
  hit.mockReturnValueOnce(document.createElement('dialog'));
  hover(510, 190);
  expect(read).toHaveBeenLastCalledWith('goal');
  follow(rows[0], false);
  sync();
  expect(read).toHaveBeenLastCalledWith('offer');
  expect(window.scrollY).toBe(0);
});

it('follows content passing underneath a stationary pointer, then falls back to the midpoint', () => {
  const { wheel, scroll, read } = setup();
  vi.spyOn(document.documentElement, 'scrollHeight', 'get').mockReturnValue(900);
  wheel(510, 365);
  expect(read).toHaveBeenLastCalledWith('need');
  scroll(25);
  expect(read).toHaveBeenLastCalledWith('goal');
  scroll(10);
  expect(read).toHaveBeenLastCalledWith('need');
  scroll(25);
  wheel(80, 365);
  scroll(30);
  expect(read).toHaveBeenLastCalledWith('need');
});
