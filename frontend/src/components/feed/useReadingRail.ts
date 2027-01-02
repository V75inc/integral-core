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

// Rows are ordered in one column. Clamp to the nearest row in a narrow gutter
// but never look through a menu, the sticky toolbar or the Field itself.
function rowAt(rows: HTMLElement[], y: number) {
  let lo = 0, hi = rows.length - 1;
  while (lo < hi) {
    const i = (lo + hi) >>> 1;
    if (rows[i].getBoundingClientRect().bottom <= y) lo = i + 1;
    else hi = i;
  }
  const top = rows[lo].getBoundingClientRect().top;
  if (lo && y < top && y - rows[lo - 1].getBoundingClientRect().bottom < top - y) return rows[lo - 1];
  return rows[lo];
}

function pointedRow(rows: HTMLElement[], x: number, y: number) {
  const row = rowAt(rows, y);
  const box = row.getBoundingClientRect();
  if (x < box.left - 12 || x > box.right + 12 || y < box.top - 8 || y > box.bottom + 8) return;
  const hit = document.elementFromPoint(x, y);
  if (hit && (row.contains(hit) || hit.contains(row))) return row;
}

export function useReadingRail(root: HTMLElement | null, hybrid: boolean, entries: readonly { id: string }[],
  onRead: (id: string) => void) {
  const handler = useRef(onRead);
  const lastRow = useRef<HTMLElement>();
  const follow = useRef<(row: HTMLElement, reveal: boolean) => void>();
  useLayoutEffect(() => { handler.current = onRead; });

  useLayoutEffect(() => {
    if (!hybrid || !root || !entries.length) {
      lastRow.current = undefined;
      return;
    }
    const rows = Array.from(root.querySelectorAll<HTMLElement>('[data-feed-row]'));
    if (!rows.length) return;
    const toolbar = root.querySelector('.sf-feed-top');
    let current: HTMLElement | undefined;
    let pinned: HTMLElement | undefined;
    let pointer: { x: number; y: number } | undefined;
    let pointed: HTMLElement | undefined;
    let lastY = window.scrollY;
    let frame = 0;
    let timer = 0;
    const resize = new ResizeObserver(schedule);
    resize.observe(root);
    if (toolbar) resize.observe(toolbar);

    function read() {
      frame = 0;
      const { top, bottom } = viewport(root!);
      // Re-hit-test after scrolling, including when the pointer hasn't moved.
      // Leaving the feed to inspect the Field keeps the last selection until
      // the document actually scrolls. No artificial scroll space is needed.
      const hovered = pointer && pointer.y >= top && pointer.y < bottom
        ? pointedRow(rows, pointer.x, pointer.y) : undefined;
      const entered = hovered && hovered !== pointed;
      pointed = hovered;
      if (hovered) release();
      const previous = current ?? lastRow.current;
      const rect = previous?.getBoundingClientRect();
      const held = previous && rect && lastY === window.scrollY && root!.contains(previous)
        && rect.bottom > top && rect.top < bottom ? previous : undefined;
      lastY = window.scrollY;
      const row = pinned ?? hovered ?? held ?? (
        lastY <= 1 ? rows[0]
          : lastY + window.innerHeight >= document.documentElement.scrollHeight - 1 ? rows[rows.length - 1]
          : rowAt(rows, (top + bottom) / 2)
      );
      const changed = row !== current;
      if (changed) {
        if (current) {
          current.removeAttribute('data-reading');
          resize.unobserve(current);
        }
        current = row;
        lastRow.current = row;
        resize.observe(row);
      }
      if (changed || entered) handler.current(row.dataset.feedRow!);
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
    }
    function track(event: PointerEvent | WheelEvent) {
      if ('pointerType' in event && (event.pointerType === 'touch' || !event.isPrimary || event.buttons)) return;
      pointer = { x: event.clientX, y: event.clientY };
      if (event.type === 'wheel') release();
      // Movement within one card must not repeatedly measure and re-draw it.
      // Keep the latest coordinates for the next scroll or resize.
      if (event.target instanceof Node && pointed?.contains(event.target)) return;
      schedule();
    }
    function forget() {
      pointer = undefined;
      pointed = undefined;
      release();
    }
    follow.current = (row, reveal) => {
      pointer = undefined;
      pointed = undefined;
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
    window.addEventListener('pointermove', track, { passive: true });
    window.addEventListener('wheel', track, { passive: true });
    window.addEventListener('blur', forget);
    document.documentElement.addEventListener('pointerleave', forget);
    window.addEventListener('touchstart', forget, { passive: true });
    window.addEventListener('keydown', forget);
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
      window.removeEventListener('pointermove', track);
      window.removeEventListener('wheel', track);
      window.removeEventListener('blur', forget);
      document.documentElement.removeEventListener('pointerleave', forget);
      window.removeEventListener('touchstart', forget);
      window.removeEventListener('keydown', forget);
      root.removeEventListener('load', schedule, true);
    };
  }, [hybrid, root, entries]);
  return useCallback((row: HTMLElement, reveal: boolean) => follow.current?.(row, reveal), []);
}
