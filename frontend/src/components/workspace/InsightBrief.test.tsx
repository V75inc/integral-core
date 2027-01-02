import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { InsightBrief } from './InsightBrief';

const original = Object.getOwnPropertyDescriptor(Element.prototype, 'animate');

afterEach(() => {
  cleanup();
  if (original) Object.defineProperty(Element.prototype, 'animate', original);
  else Reflect.deleteProperty(Element.prototype, 'animate');
  vi.unstubAllGlobals();
});

function setup(reduced = false) {
  const animate = vi.fn(() => ({ cancel: vi.fn() }));
  Object.defineProperty(Element.prototype, 'animate', { configurable: true, value: animate });
  vi.stubGlobal('matchMedia', () => ({ matches: reduced, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
  const brief = (pair: string, text: string, expanded = false) =>
    <InsightBrief pair={pair} text={text} controls="sources" expanded={expanded} toggle={vi.fn()} />;
  const { rerender } = render(brief('a', 'First insight'));
  return { animate, show: (...args: Parameters<typeof brief>) => rerender(brief(...args)) };
}

it('replays on return and revision, without restarting for references or unchanged refreshes', () => {
  const { animate, show } = setup();
  const button = screen.getByRole('button', { name: /First insight/ });
  expect(animate).toHaveBeenCalledTimes(2);
  fireEvent.click(button);
  show('a', 'First insight', true);
  show('a', 'First insight');
  expect(animate).toHaveBeenCalledTimes(2);
  show('b', 'Second insight');
  expect(animate).toHaveBeenCalledTimes(4);
  show('a', 'First insight', true);
  expect(animate.mock.results[3].value.cancel).toHaveBeenCalledOnce();
  expect(animate).toHaveBeenCalledTimes(6);
  expect(button).toHaveAccessibleName(/First insight/);
  show('a', 'Updated insight', true);
  expect(animate).toHaveBeenCalledTimes(8);
  fireEvent.focus(button);
  expect(button).not.toHaveAttribute('data-revealing');
});

it('shows each selection immediately with reduced motion', () => {
  const { animate, show } = setup(true);
  show('b', 'Second insight');
  show('a', 'First insight');
  expect(screen.getByRole('button')).toHaveTextContent('First insight');
  expect(animate).not.toHaveBeenCalled();
});
