import { useState } from "react";
import { ChevronRight, Database, Filter, ListTree, LoaderCircle } from "lucide-react";
import type { DrillInfo } from "../lib/contracts";
import { drillTargets } from "../lib/slicing";
import { Popover, PopoverAnchor, PopoverContent } from "./ui/popover";

export type Point = {
  /** Where the click landed, in viewport pixels. */
  at: { x: number; y: number };
  category: unknown;
  series: string | null;
  /** The clicked value as the reader sees it ("Development", "Oct 2026"). */
  label: string;
};

/**
 * What a click on a chart point offers: drill down one level in place, break down by another
 * dimension, narrow the whole page to the value, or open the transactions behind it.
 */
export function PointMenu({
  point,
  drill,
  busy,
  filterLabel,
  onDrill,
  onFilter,
  onSource,
  onClose,
}: {
  point: Point | null;
  drill: DrillInfo | null | undefined;
  busy?: boolean;
  /** "Show only Development on this page", or null when the value cannot filter the page. */
  filterLabel: string | null;
  onDrill: (to: string) => void;
  onFilter: () => void;
  onSource: () => void;
  onClose: () => void;
}) {
  const [more, setMore] = useState(false);
  const { suggested, others } = drillTargets(drill);
  return (
    <Popover
      open={!!point}
      onOpenChange={(open) => {
        if (!open) {
          setMore(false);
          onClose();
        }
      }}
    >
      <PopoverAnchor asChild>
        <span className="point-anchor" style={{ left: point?.at.x ?? 0, top: point?.at.y ?? 0 }} aria-hidden="true" />
      </PopoverAnchor>
      <PopoverContent className="point-menu" align="start" sideOffset={6} aria-label={`Options for ${point?.label ?? "this point"}`}>
        <div className="point-menu-title">{point?.label}</div>
        {suggested && (
          <button className="point-menu-item primary" disabled={busy} onClick={() => onDrill(suggested.id)}>
            {busy ? <LoaderCircle className="spin" size={15} /> : <ListTree size={15} />}
            Drill down to {suggested.label.toLowerCase()}
          </button>
        )}
        {others.length > 0 && (
          <>
            <button className="point-menu-item" aria-expanded={more} onClick={() => setMore(!more)} disabled={busy}>
              <ChevronRight size={15} className={more ? "rotated" : ""} />
              Break down by…
            </button>
            {more && (
              <div className="point-menu-options" role="group" aria-label="Break down by">
                {others.map((o) => (
                  <button key={o.id} className="point-menu-option" disabled={busy} onClick={() => onDrill(o.id)}>
                    {o.label}
                  </button>
                ))}
              </div>
            )}
          </>
        )}
        {filterLabel && (
          <button className="point-menu-item" onClick={onFilter}>
            <Filter size={15} />
            {filterLabel}
          </button>
        )}
        <button className="point-menu-item" onClick={onSource}>
          <Database size={15} />
          See the transactions
        </button>
      </PopoverContent>
    </Popover>
  );
}
