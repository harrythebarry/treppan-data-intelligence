import { known } from '../format';

/** A trend line, drawn from tokens. Decorative: the widget states the figure in text. */
export function Sparkline({ values: all, good }: { values: (number | null)[]; good: boolean }) {
  const values = all.filter(known);
  if (values.length < 2) return null;
  const mn = Math.min(...values);
  const mx = Math.max(...values);
  const sp = mx - mn || 1;
  const pts = values.map((v, i) => `${(2 + (i * 116) / (values.length - 1)).toFixed(1)},${(25 - ((v - mn) / sp) * 22).toFixed(1)}`).join(' ');
  return (
    <svg className="di-spark" viewBox="0 0 120 28" preserveAspectRatio="none" aria-hidden="true">
      <polyline points={pts} fill="none" style={{ stroke: good ? 'var(--chart-good)' : 'var(--chart-bad)' }} strokeWidth={1.8} strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
