/* oxlint-disable react/set-state-in-effect -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useEffect, useId, useRef, useState } from "react";

/** Small visual pieces in the style of the 21st.dev stat cards: an animated figure and a sparkline. */

/** No animation where motion is reduced, or where the page cannot say (a test document). */
const reduced = () => typeof matchMedia !== "function" || matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Counts from the previous figure to the new one. The text it shows is always produced by
 * `format`, so units and rounding come from the same formatter as everywhere else; the browser
 * never computes a business figure, it only animates between two the server sent.
 */
export function AnimatedNumber({ value, format, duration = 650 }: { value: number | null; format: (n: number) => string; duration?: number }) {
  // The first paint already starts the count, so the exact figure never flashes before it.
  const [shown, setShown] = useState(() => (value === null || reduced() ? value : value * 0.92));
  const from = useRef<number | null>(null);
  useEffect(() => {
    if (value === null || reduced()) {
      setShown(value);
      from.current = value;
      return;
    }
    const start = from.current ?? value * 0.92;
    const begin = performance.now();
    let frame = 0;
    const step = (now: number) => {
      const t = Math.min(1, (now - begin) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      setShown(start + (value - start) * eased);
      if (t < 1) frame = requestAnimationFrame(step);
      else from.current = value;
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, duration]);
  // The settled figure is the exact one the server sent, formatted once.
  const text = shown === null ? "–" : format(shown === value ? value : shown);
  return <span className="animated-number">{text}</span>;
}

/** A twelve-point line with a soft fill. Tone follows whether the latest move is good. */
export function Sparkline({
  values,
  tone = "neutral",
  label,
  unfinished = false,
}: {
  values: (number | null)[];
  tone?: "good" | "bad" | "neutral";
  label?: string;
  /** The last point is a month still running: its segment is dashed and its dot hollow. */
  unfinished?: boolean;
}) {
  const id = "spark-" + useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const points = values.map((v, i) => ({ i, v })).filter((p): p is { i: number; v: number } => p.v !== null && Number.isFinite(p.v));
  if (points.length < 2) return null;
  const width = 120;
  const height = 34;
  const min = Math.min(...points.map((p) => p.v));
  const max = Math.max(...points.map((p) => p.v));
  const span = max - min || 1;
  const x = (i: number) => (i / Math.max(1, values.length - 1)) * width;
  const y = (v: number) => height - 3 - ((v - min) / span) * (height - 6);
  const path = (ps: typeof points) => ps.map((p, k) => `${k ? "L" : "M"}${x(p.i).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");
  const settled = unfinished && points.length > 2 ? points.slice(0, -1) : points;
  const line = path(settled);
  const tail = settled.length < points.length ? path(points.slice(-2)) : null;
  const area = `${line} L${x(settled[settled.length - 1].i).toFixed(1)},${height} L${x(settled[0].i).toFixed(1)},${height} Z`;
  const last = points[points.length - 1];
  return (
    <svg className={"sparkline " + tone} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" role="img" aria-label={label}>
      <defs>
        <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor="currentColor" stopOpacity="0.22" />
          <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d={area} fill={`url(#${id})`} />
      <path d={line} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      {tail && (
        <path d={tail} fill="none" stroke="currentColor" strokeOpacity="0.55" strokeWidth="1.6" strokeDasharray="3 3" vectorEffect="non-scaling-stroke" />
      )}
      {/* A zero-length round-capped stroke stays a circle however the line is stretched. */}
      <path d={`M${x(last.i).toFixed(1)},${y(last.v).toFixed(1)} h0.01`} stroke="currentColor" strokeWidth="6" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      {tail && (
        <path d={`M${x(last.i).toFixed(1)},${y(last.v).toFixed(1)} h0.01`} stroke="var(--surface)" strokeWidth="3.2" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      )}
    </svg>
  );
}
