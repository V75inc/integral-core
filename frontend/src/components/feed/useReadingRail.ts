import { useCallback, useLayoutEffect, useRef } from 'react';

// The native Feed scrolls the document. Its sticky header can move or wrap
// when the system banner, Chat dock, text scale or viewport changes.
function viewport(root: HTMLElement) {
  const top = root.querySelector('.sf-feed-top')?.getBoundingClientRect().bottom ?? 0;
  const visual = window.visualViewport;
  return {
    top: Math.max(top, visual?.offsetTop ?? 0),
    bottom: visual ? visual.offsetTop + visual.height : window.innerHeight,
  };
}

function measure(row: HTMLElement) {
  const block = row.querySelector<HTMLElement>('[data-entry-intro]');
  const dot = row.querySelector<HTMLElement>('[data-entry-dot]');
  if (!block || !dot) return;
  const title = block.querySelector(':scope > h3')?.getBoundingClientRect();
  const detail = block.querySelector<HTMLElement>('.entry-meta-grid > :first-child, [data-card-column] > :first-child, [data-entry-summary]');
  const intro = block.getBoundingClientRect();
  const top = title?.top ?? detail?.getBoundingClientRect().top ?? intro.top;
  // Bound multiline text to the introduction, even for expanded Markdown,
  // grouped fields or a long attachment caption. Never use the card height.
  let end = title?.bottom ?? top;
  if (detail) {
    const sub = detail.getBoundingClientRect();
    const line = parseFloat(getComputedStyle(detail).lineHeight) || 21;
    end = Math.max(end, Math.min(sub.bottom, sub.top + 2 * line));
  }
  const height = Math.min(intro.bottom, end, top + 112) - top;
  if (height <= 0) return;
  return { top, height, offset: top - dot.getBoundingClientRect().top };
}

export function useReadingRail(root: HTMLElement | null, hybrid: boolean, entries: readonly { id: string }[],
  onRead: (id: string) => void) {
  const handler = useRef(onRead);
  const follow = useRef<(row: HTMLElement, reveal: boolean) => void>();
  useLayoutEffect(() => { handler.current = onRead; });

  useLayoutEffect(() => {
    if (!hybrid || !root || !entries.length) return;
    const rows = Array.from(root.querySelectorAll<HTMLElement>('[data-feed-row]'));
    if (!rows.length) return;
    const toolbar = root.querySelector('.sf-feed-top');
    let current: HTMLElement | undefined;
    let pinned: HTMLElement | undefined;
    let frame = 0;
    let timer = 0;
    const resize = new ResizeObserver(schedule);
    resize.observe(root);
    if (toolbar) resize.observe(toolbar);

    function read() {
      frame = 0;
      const { top, bottom } = viewport(root!);
      const middle = (top + bottom) / 2;
      // The original interaction follows the reading midpoint, including
      // unconnected entries. Only a real shared source can select a node.
      let lo = 0, hi = rows.length - 1;
      while (lo < hi) {
        const i = (lo + hi) >>> 1;
        if (rows[i].getBoundingClientRect().bottom <= middle) lo = i + 1;
        else hi = i;
      }
      if (window.scrollY <= 1) lo = 0;
      else if (window.scrollY + window.innerHeight >= document.documentElement.scrollHeight - 1) lo = rows.length - 1;
      const row = pinned ?? rows[lo];
      if (row !== current) {
        if (current) {
          current.removeAttribute('data-reading');
          resize.unobserve(current);
        }
        current = row;
        resize.observe(row);
        handler.current(row.dataset.feedRow!);
      }
      const intro = measure(row);
      const room = bottom - top;
      if (!intro || room <= 0) {
        row.removeAttribute('data-reading');
        return;
      }
      const visible = Math.min(bottom, intro.top + intro.height) - Math.max(top, intro.top);
      const gap = Math.min(12, Math.max(0, (room - intro.height) * .2));
      const drawn = row.hasAttribute('data-reading');
      const eligible = intro.top >= top + (drawn ? 0 : gap)
        && visible >= Math.min(room, intro.height) * (drawn ? .6 : .76);
      if (eligible) {
        row.style.setProperty('--read-top', intro.offset + 'px');
        row.style.setProperty('--read-height', intro.height + 'px');
      }
      row.toggleAttribute('data-reading', eligible);
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(read);
    }
    function release() {
      if (!pinned) return;
      window.clearTimeout(timer);
      pinned = undefined;
      schedule();
    }
    follow.current = (row, reveal) => {
      pinned = row;
      window.clearTimeout(timer);
      if (reveal) {
        const { top, bottom } = viewport(root);
        const box = row.getBoundingClientRect();
        if (box.top < top || box.bottom > bottom) {
          const space = Math.max(0, (bottom - top - box.height) / 2);
          window.scrollBy({ top: box.top - top - space,
            behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
        }
      }
      // Recheck visibility during travel. A real input cancels the pin
      // immediately, even if a smooth scroll is still settling.
      schedule();
      timer = window.setTimeout(() => { pinned = undefined; }, 750);
    };
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule);
    window.visualViewport?.addEventListener('resize', schedule);
    window.addEventListener('wheel', release, { passive: true });
    window.addEventListener('touchstart', release, { passive: true });
    window.addEventListener('keydown', release);
    root.addEventListener('load', schedule, true);
    read();
    return () => {
      follow.current = undefined;
      cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      resize.disconnect();
      current?.removeAttribute('data-reading');
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
      window.visualViewport?.removeEventListener('resize', schedule);
      window.removeEventListener('wheel', release);
      window.removeEventListener('touchstart', release);
      window.removeEventListener('keydown', release);
      root.removeEventListener('load', schedule, true);
    };
  }, [hybrid, root, entries]);
  return useCallback((row: HTMLElement, reveal: boolean) => follow.current?.(row, reveal), []);
}
