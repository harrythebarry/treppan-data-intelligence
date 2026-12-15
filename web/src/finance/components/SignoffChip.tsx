/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { BadgeCheck, CircleAlert, FlaskConical, PencilLine, ShieldCheck } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "./ui/popover";
import type { Signoff } from "../lib/contracts";

export const SIGNOFF: Record<string, { short: string; icon: typeof ShieldCheck }> = {
  reconciled: { short: "Reconciled", icon: ShieldCheck },
  draft: { short: "Proposed definition", icon: PencilLine },
  projection: { short: "Projection", icon: FlaskConical },
  under_review: { short: "Under review", icon: CircleAlert },
  certified: { short: "Certified", icon: BadgeCheck },
};

export function SignoffChip({ signoff, compact = false }: { signoff?: Signoff | null; compact?: boolean }) {
  if (!signoff) return null;
  const known = SIGNOFF[signoff.state] ?? { short: signoff.label, icon: ShieldCheck };
  const Icon = known.icon;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button
          className={`signoff signoff-${signoff.state}` + (compact ? " compact" : "")}
          aria-label={`Sign-off: ${signoff.label}. Show details`}
          onClick={(e) => e.stopPropagation()}
        >
          <Icon size={12} />
          {!compact && <span>{known.short}</span>}
        </button>
      </PopoverTrigger>
      <PopoverContent className="signoff-popover" align="start" onClick={(e) => e.stopPropagation()}>
        <div className={`signoff-head signoff-${signoff.state}`}>
          <Icon size={14} />
          <strong>{signoff.label}</strong>
        </div>
        {signoff.reasons.length > 0 && (
          <ul>
            {signoff.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        )}
        <dl>
          {signoff.owner && (
            <>
              <dt>Owner</dt>
              <dd>{signoff.owner}</dd>
            </>
          )}
          {signoff.reconciles_to && (
            <>
              <dt>Reconciles to</dt>
              <dd>{signoff.reconciles_to}</dd>
            </>
          )}
        </dl>
      </PopoverContent>
    </Popover>
  );
}
