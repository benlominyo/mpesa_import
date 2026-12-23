/**
 * Reports whether the page is scrolled, with a gap between the enter and
 * leave thresholds so the state does not flicker at the edge.
 */
export function watchScroll(win: Window, onChange: (scrolled: boolean) => void, enterAt = 48, leaveAt = 24): () => void {
  let scrolled = win.scrollY > enterAt;
  let pending = false;
  onChange(scrolled);
  const update = () => {
    pending = false;
    const next = scrolled ? win.scrollY >= leaveAt : win.scrollY > enterAt;
    if (next !== scrolled) {
      scrolled = next;
      onChange(scrolled);
    }
  };
  const onScroll = () => {
    if (pending) return;
    pending = true;
    win.requestAnimationFrame(update);
  };
  win.addEventListener("scroll", onScroll, { passive: true });
  return () => win.removeEventListener("scroll", onScroll);
}
