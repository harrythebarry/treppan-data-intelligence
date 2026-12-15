/** Where a lens chart puts the objective's label (pure geometry, tested in `logic.test.ts`). */

/** Roughly how wide the objective's label is, in chart units (9.5px semibold). */
export const labelWidth = (text: string) => text.length * 5.6 + 4;

/**
 * Where the objective's label sits: at the start or the end of the dashed line, above or below it, wherever it is
 * farthest from the trend's points (so it never covers the latest point). Pure, for the tests.
 */
export function labelSpot(points: readonly { x: number; y: number }[], gy: number, width: number, box: { left: number; right: number; top: number; bottom: number }): { x: number; y: number; anchor: 'start' | 'end' } {
  const spots = [
    { x: box.left + 2, anchor: 'start' as const, x0: box.left, x1: box.left + width },
    { x: box.right, anchor: 'end' as const, x0: box.right - width, x1: box.right },
  ].flatMap((h) => [
    { ...h, y: gy - 4, top: gy - 13, bottom: gy - 2 },
    { ...h, y: gy + 11, top: gy + 2, bottom: gy + 13 },
  ]);
  const fits = spots.filter((s) => s.top >= box.top - 12 && s.bottom <= box.bottom);
  const clearance = (s: (typeof spots)[number]) => {
    const near = points.filter((p) => p.x >= s.x0 - 4 && p.x <= s.x1 + 4);
    if (!near.length) return 99;
    return Math.min(...near.map((p) => (p.y < s.top ? s.top - p.y : p.y > s.bottom ? p.y - s.bottom : -1)));
  };
  const best = (fits.length ? fits : spots).reduce((a, b) => (clearance(b) > clearance(a) ? b : a));
  return { x: best.x, y: best.y, anchor: best.anchor };
}
