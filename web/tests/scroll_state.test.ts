import { describe, expect, it, vi } from "vitest";
import { watchScroll } from "../src/shell/scroll_state";

function fakeWindow() {
  const listeners = new Set<() => void>();
  const win = {
    scrollY: 0,
    addEventListener: vi.fn((_type: string, fn: () => void) => listeners.add(fn)),
    removeEventListener: vi.fn((_type: string, fn: () => void) => listeners.delete(fn)),
    requestAnimationFrame: (fn: FrameRequestCallback) => { fn(0); return 1; },
  };
  const scrollTo = (y: number) => { win.scrollY = y; for (const fn of listeners) fn(); };
  return { win: win as unknown as Window, listeners, scrollTo };
}

describe("watchScroll", () => {
  it("reports the initial state once", () => {
    const { win } = fakeWindow();
    const calls: boolean[] = [];
    watchScroll(win, (s) => calls.push(s));
    expect(calls).toEqual([false]);
  });

  it("enters above 48 and leaves below 24 with hysteresis", () => {
    const { win, scrollTo } = fakeWindow();
    const calls: boolean[] = [];
    watchScroll(win, (s) => calls.push(s));
    scrollTo(30);
    expect(calls).toEqual([false]);
    scrollTo(60);
    expect(calls).toEqual([false, true]);
    scrollTo(40);
    expect(calls).toEqual([false, true]);
    scrollTo(10);
    expect(calls).toEqual([false, true, false]);
  });

  it("unsubscribe removes the listener", () => {
    const { win, listeners, scrollTo } = fakeWindow();
    const calls: boolean[] = [];
    const stop = watchScroll(win, (s) => calls.push(s));
    expect(listeners.size).toBe(1);
    stop();
    expect(listeners.size).toBe(0);
    scrollTo(100);
    expect(calls).toEqual([false]);
  });
});
