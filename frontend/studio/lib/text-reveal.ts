/** A short display buffer for text already received from the server. */
export function createTextReveal(initial = '') {
  let target = initial, shown = initial, ends: number[] = [], index = 0;
  let last = 0, deadline = 0, credit = 0;
  const segmenter = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter(undefined, { granularity: 'grapheme' }) : null;
  function flush() { shown = target; ends = []; index = 0; credit = 0; return shown; }
  return {
    get value() { return shown; },
    get pending() { return shown !== target; },
    update(text: string, animate: boolean, now: number) {
      const appended = text.startsWith(target);
      const changed = text !== target;
      const wasPending = shown !== target;
      target = text;
      // A revision, stop, restored history or reduced motion must not replay old text.
      if (!animate || !appended) return flush();
      if (!changed) return shown;
      const rest = target.slice(shown.length);
      ends = segmenter ? Array.from(segmenter.segment(rest), part => shown.length + part.index + part.segment.length) : [target.length];
      index = 0;
      if (!wasPending) { credit = 0; last = now; }
      // Large bursts catch up promptly instead of turning a finished answer into a long animation.
      deadline = now + Math.min(450, Math.max(90, ends.length * 12));
      return shown;
    },
    advance(now: number) {
      if (shown === target) return shown;
      if (now >= deadline) return flush();
      const elapsed = Math.max(0, Math.min(100, now - last)); last = now;
      credit += Math.max(70, (ends.length - index) / .18) * elapsed / 1000;
      const count = Math.min(ends.length - index, Math.floor(credit));
      credit -= count; index += count;
      if (count) shown = target.slice(0, ends[index - 1]);
      return shown;
    },
    flush,
  };
}
