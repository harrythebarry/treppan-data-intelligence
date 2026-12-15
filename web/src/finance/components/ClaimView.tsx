/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useState } from "react";
import { CircleCheck, CircleDot, CircleHelp, CircleSlash, CircleX, History, Lightbulb, Scale } from "lucide-react";
import { api, jsonPost } from "../lib/api";
import type { AnalysisResult, PageFilters } from "../lib/contracts";
import { formatDate } from "../lib/format";
import {
  KIND_LABELS,
  claimFigure,
  claimSchema,
  recheckSchema,
  type Assertion,
  type Claim,
  type Comovement,
  type DriverRow,
  type Recheck,
  type VerdictKey,
} from "../lib/claims";
import { Button } from "./ui/button";
import { ErrorNotice } from "./common";
import { SignoffChip } from "./SignoffChip";
import "./claims.css";

const ICONS: Record<VerdictKey, typeof CircleCheck> = {
  supported: CircleCheck,
  partly_supported: CircleDot,
  contradicted: CircleX,
  inconclusive: CircleHelp,
  not_testable: CircleSlash,
  explained: Lightbulb,
};

/** The claim the server checked, or null for any other answer. */
export function claimOf(result: AnalysisResult): Claim | null {
  if (result.type !== "claim") return null;
  const parsed = claimSchema.safeParse((result as Record<string, unknown>).claim);
  return parsed.success ? parsed.data : null;
}

export function VerdictPill({ verdict, label, large = false }: { verdict: VerdictKey; label: string; large?: boolean }) {
  const Icon = ICONS[verdict];
  return (
    <span className={`verdict-pill verdict-${verdict}${large ? " large" : ""}`}>
      <Icon size={large ? 16 : 13} aria-hidden />
      {label}
    </span>
  );
}

function Strength({ value }: { value?: Assertion["strength"] }) {
  if (!value) return null;
  const level = { weak: 1, moderate: 2, strong: 3 }[value];
  return (
    <span className="evidence-strength" title={`Evidence: ${value}`}>
      <span aria-hidden className="bars">
        {[1, 2, 3].map((i) => (
          <i key={i} className={i <= level ? "on" : ""} />
        ))}
      </span>
      Evidence {value}
    </span>
  );
}

const PART_SUMMARY: [VerdictKey, string][] = [
  ["supported", "supported"],
  ["partly_supported", "partly supported"],
  ["contradicted", "contradicted"],
  ["inconclusive", "inconclusive"],
  ["not_testable", "not testable"],
  ["explained", "explained"],
];

/** The verdict on the whole claim, first, with the option to test it on every load. */
export function ClaimBanner({ result, claim, filters }: { result: AnalysisResult; claim: Claim; filters: PageFilters }) {
  const [loads, setLoads] = useState<Recheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const plan = (result as Record<string, unknown>).claim_plan;
  const testable = claim.assertions.some((a) => a.verdict !== "not_testable");
  async function recheck() {
    setBusy(true);
    setError(undefined);
    try {
      setLoads(await api("/claims/recheck", recheckSchema, jsonPost({ plan, filters })));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }
  const parts = claim.assertions.length;
  const summary = PART_SUMMARY.filter(([key]) => claim.counts[key])
    .map(([key, words]) => `${claim.counts[key]} ${words}`)
    .join(" · ");
  return (
    <section className={`claim-banner verdict-edge-${claim.verdict}`} aria-label="Verdict on the claim">
      <div className="claim-banner-top">
        <span className="eyebrow">
          <Scale size={13} /> Claim check
        </span>
        <VerdictPill verdict={claim.verdict} label={claim.verdict_label} large />
      </div>
      <blockquote className="claim-statement">{claim.statement}</blockquote>
      <div className="claim-meta">
        <span>
          {parts} {parts === 1 ? "part" : "parts"} tested{summary ? ": " + summary : ""}
        </span>
        <span>On the load of {formatDate(claim.as_of)}</span>
        <SignoffChip signoff={claim.signoff} compact />
        {testable && !!plan && (
          <Button variant="outline" size="sm" onClick={() => void recheck()} disabled={busy}>
            <History /> {busy ? "Testing every load…" : loads ? "Test again" : "Test on every load"}
          </Button>
        )}
      </div>
      <ErrorNotice error={error} />
      {loads && <LoadTimeline loads={loads} current={claim.as_of} />}
    </section>
  );
}

/** The same assertions on each load: a verdict that changes shows when the evidence did. */
function LoadTimeline({ loads, current }: { loads: Recheck; current: string }) {
  const changed = new Set(loads.loads.map((l) => l.verdict)).size > 1;
  return (
    <div className="load-timeline">
      <p className="small-muted">
        {changed
          ? "The verdict changed between loads: the evidence moved as new extracts arrived."
          : "The verdict is the same on every load."}
      </p>
      <ol>
        {loads.loads.map((load) => (
          <li key={load.publication_id} className={load.as_of === current ? "current" : ""}>
            <div className="load-date">
              {formatDate(load.as_of)}
              {load.as_of === current && <small>This answer</small>}
            </div>
            <VerdictPill verdict={load.verdict} label={load.verdict_label} />
            <ul>
              {load.assertions.map((a) => (
                <li key={a.id} title={a.finding}>
                  <span className={`verdict-dot verdict-${a.verdict}`} aria-label={a.verdict_label} />
                  {a.finding}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Each part of the claim with the figures, drivers and test behind its verdict. */
export function ClaimAssertions({ claim }: { claim: Claim }) {
  return (
    <div className="claim-assertions">
      {claim.assertions.map((a, i) => (
        <AssertionCard key={a.id} assertion={a} index={i + 1} />
      ))}
      {claim.caveats.length > 0 && (
        <ul className="claim-caveats">
          {claim.caveats.map((c) => (
            <li key={c}>{c}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function AssertionCard({ assertion: a, index }: { assertion: Assertion; index: number }) {
  return (
    <article className={`assertion-card verdict-edge-${a.verdict}`}>
      <header>
        <span className="assertion-index">{index}</span>
        <span className="kind-chip">{KIND_LABELS[a.kind] ?? a.kind}</span>
        <VerdictPill verdict={a.verdict} label={a.verdict_label} />
        <Strength value={a.strength} />
      </header>
      <h4>{a.text}</h4>
      <p className="assertion-finding">{a.finding}</p>
      {a.figures.length > 0 && (
        <div className="claim-figures">
          {a.figures.map((f, i) => (
            <div key={f.label + i} className={"claim-figure role-" + f.role}>
              <span title={f.label}>{f.label}</span>
              <b>{claimFigure(f.value as number, f.unit, f.role === "change")}</b>
            </div>
          ))}
        </div>
      )}
      {a.identity && (
        <DriverBars
          title="By component"
          note={
            a.identity.method === "ratio"
              ? "How the change in the two sums behind the percentage moved it"
              : "Components that add up to the figure"
          }
          unit={a.identity.unit}
          rows={a.identity.terms.map((t) => ({
            member: t.label,
            contribution: t.contribution,
            share: t.share,
            claimed: t.claimed,
          }))}
        />
      )}
      {a.drivers.map((split) => (
        <DriverBars
          key={split.dimension}
          title={"By " + split.dimension_label.toLowerCase()}
          note={`Contribution to the change against ${split.compared_with ?? "the earlier figure"}`}
          unit={split.unit}
          rows={split.rows}
        />
      ))}
      {a.comovement && <ComovementView data={a.comovement} />}
      {(a.test || a.caveats.length > 0) && (
        <details className="assertion-test">
          <summary>How this was tested</summary>
          {a.test && <p>{a.test}</p>}
          {a.caveats.map((c) => (
            <p key={c} className="small-muted">
              {c}
            </p>
          ))}
          {a.signoff && (
            <p className="small-muted">
              Figure status: <SignoffChip signoff={a.signoff} compact />
            </p>
          )}
        </details>
      )}
    </article>
  );
}

const OFFSETTING = 2;

/** Contributions to a change as bars either side of zero. They add up to the change. */
function DriverBars({
  title,
  note,
  unit,
  rows,
}: {
  title: string;
  note: string;
  unit: string;
  rows: Pick<DriverRow, "member" | "contribution" | "share" | "claimed" | "rest">[];
}) {
  const max = Math.max(...rows.map((r) => Math.abs(r.contribution)), 1e-9);
  // When movements largely cancel out, a share of the small net change means nothing.
  const offsetting = rows.some((r) => Math.abs(r.share ?? 0) > OFFSETTING);
  return (
    <figure className="driver-bars">
      <figcaption>
        <b>{title}</b>
        <span>{note}</span>
        {offsetting && <span>These movements largely cancel out, so shares of the small net change are not shown.</span>}
      </figcaption>
      {rows.map((r) => {
        const width = (Math.abs(r.contribution) / max) * 50;
        const negative = r.contribution < 0;
        return (
          <div key={r.member} className={"driver-row" + (r.claimed ? " claimed" : "") + (r.rest ? " rest" : "")}>
            <span className="driver-name" title={r.member}>
              {r.member}
              {r.claimed && <small>claimed</small>}
            </span>
            <span className="driver-track" aria-hidden>
              <i
                className={negative ? "neg" : "pos"}
                style={negative ? { right: "50%", width: width + "%" } : { left: "50%", width: width + "%" }}
              />
            </span>
            <span className="driver-value">
              {claimFigure(r.contribution, unit, true)}
              {!offsetting && r.share !== null && r.share !== undefined && <small>{claimFigure(r.share * 100, "%")} of change</small>}
            </span>
          </div>
        );
      })}
    </figure>
  );
}

/** Two monthly series on one scale each, to see whether they move together. */
function ComovementView({ data }: { data: Comovement }) {
  const points = data.series.filter((p) => p.outcome !== null && p.driver !== null);
  const line = (key: "outcome" | "driver") => {
    const values = points.map((p) => p[key] as number);
    const lo = Math.min(...values);
    const span = Math.max(...values) - lo || 1;
    return values
      .map((v, i) => `${(i / Math.max(points.length - 1, 1)) * 300},${56 - ((v - lo) / span) * 52}`)
      .join(" ");
  };
  return (
    <figure className="comovement">
      <figcaption>
        <b>Moving together</b>
        <span>
          Correlation of month-on-month changes over {data.months} months: <strong>{data.correlation.toFixed(2)}</strong> ({data.strength})
          {data.lagged_correlation !== null && data.lagged_correlation !== undefined && (
            <> · with {data.driver_label.toLowerCase()} a month earlier: {data.lagged_correlation.toFixed(2)}</>
          )}
        </span>
      </figcaption>
      {points.length > 1 && (
        <svg viewBox="0 0 300 60" preserveAspectRatio="none" role="img" aria-label="The two figures month by month, each on its own scale">
          <polyline className="outcome" points={line("outcome")} />
          <polyline className="driver" points={line("driver")} />
        </svg>
      )}
      <div className="comovement-key">
        <span className="outcome">{String((data as Record<string, unknown>).outcome_label ?? "The figure")}</span>
        <span className="driver">{data.driver_label}</span>
      </div>
    </figure>
  );
}
