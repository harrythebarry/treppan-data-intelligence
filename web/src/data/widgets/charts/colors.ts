import type { VizTone } from '../../../features/data/types';

/** Chart colours come from the theme's series tokens (Decision-Intelligence's --series-* and --ord-*), never hex. */
export const VIZ: Record<VizTone, string> = {
  viz1: 'var(--series-1)',
  viz2: 'var(--series-3)',
  viz3: 'var(--series-4)',
  viz4: 'var(--series-2)',
  muted: 'var(--ord-2)',
};

/** A bar against its target: on target in the first series colour, close in amber, short in rose. Without a target, a
 *  loss is rose too. */
export const barColour = (v: number, target?: number): string => (target === undefined ? (v < 0 ? VIZ.viz3 : VIZ.viz1) : v >= target ? VIZ.viz1 : v >= target - 5 ? VIZ.viz2 : VIZ.viz3);
