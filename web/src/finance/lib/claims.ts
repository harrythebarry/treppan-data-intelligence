import { z } from "zod";
import { signoffSchema } from "./contracts";
import { formatMoneyShort, formatNumber, formatPercent } from "./format";

/** A claim checked against the ledger (docs/API.md, "Check a claim"). The server decides every
 * verdict; these schemas only read what it sent. */

const text = z.string();
const maybeText = z.string().nullable().optional();
const number = z.number().nullable().optional();

export const VERDICT_KEYS = ["supported", "partly_supported", "contradicted", "inconclusive", "not_testable", "explained"] as const;
export type VerdictKey = (typeof VERDICT_KEYS)[number];

const figureSchema = z.object({ label: text, value: z.union([z.number(), z.string(), z.null()]), unit: maybeText, role: text }).passthrough();
export type ClaimFigure = z.infer<typeof figureSchema>;

const driverRowSchema = z
  .object({
    member: text,
    current: number,
    previous: number,
    contribution: z.number(),
    share: number,
    claimed: z.boolean().optional(),
    rest: z.boolean().optional(),
  })
  .passthrough();
export type DriverRow = z.infer<typeof driverRowSchema>;

const splitSchema = z
  .object({
    dimension: text,
    dimension_label: text,
    method: text,
    unit: text,
    value_unit: maybeText,
    total_change: z.number(),
    compared_with: maybeText,
    rows: z.array(driverRowSchema),
  })
  .passthrough();
export type DriverSplit = z.infer<typeof splitSchema>;

const identitySchema = z
  .object({
    method: text,
    unit: text,
    component_unit: maybeText,
    total_change: z.number(),
    compared_with: maybeText,
    terms: z.array(
      z
        .object({
          measure: maybeText,
          label: text,
          change: z.number(),
          contribution: z.number(),
          share: number,
          claimed: z.boolean().optional(),
        })
        .passthrough(),
    ),
  })
  .passthrough();

const comovementSchema = z
  .object({
    driver_label: text,
    months: z.number(),
    correlation: z.number(),
    lagged_correlation: number,
    strength: text,
    series: z.array(z.object({ month: text, outcome: z.number().nullable(), driver: z.number().nullable() })).default([]),
  })
  .passthrough();
export type Comovement = z.infer<typeof comovementSchema>;

export const assertionSchema = z
  .object({
    id: text,
    text: text,
    kind: text,
    verdict: z.enum(VERDICT_KEYS),
    verdict_label: text,
    test: maybeText,
    finding: text,
    strength: z.enum(["strong", "moderate", "weak"]).nullable().optional(),
    figures: z.array(figureSchema).default([]),
    drivers: z.array(splitSchema).default([]),
    identity: identitySchema.nullable().optional(),
    comovement: comovementSchema.nullable().optional(),
    caveats: z.array(text).default([]),
    error: maybeText,
    signoff: signoffSchema.nullable().optional(),
  })
  .passthrough();
export type Assertion = z.infer<typeof assertionSchema>;

export const claimSchema = z
  .object({
    statement: text,
    verdict: z.enum(VERDICT_KEYS),
    verdict_label: text,
    testable: z.boolean(),
    reason: maybeText,
    as_of: text,
    counts: z.record(z.string(), z.number()).default({}),
    assertions: z.array(assertionSchema),
    signoff: signoffSchema.nullable().optional(),
    caveats: z.array(text).default([]),
  })
  .passthrough();
export type Claim = z.infer<typeof claimSchema>;

export const recheckSchema = z.object({
  loads: z.array(
    z
      .object({
        publication_id: text,
        as_of: text,
        label: maybeText,
        verdict: z.enum(VERDICT_KEYS),
        verdict_label: text,
        assertions: z.array(
          z.object({ id: text, text: text, verdict: z.enum(VERDICT_KEYS), verdict_label: text, finding: text }).passthrough(),
        ),
      })
      .passthrough(),
  ),
});
export type Recheck = z.infer<typeof recheckSchema>;

export const KIND_LABELS: Record<string, string> = {
  level: "Level",
  change: "Change",
  trend: "Trend",
  rank: "Ranking",
  compare: "Comparison",
  share: "Share",
  cause: "Cause",
};

/** A figure in its unit: AED 2.4M, 91.7%, +6.6 pp, 42 days. */
export function claimFigure(value: number | string | null | undefined, unit?: string | null, sign = false): string {
  if (value === null || value === undefined || value === "") return "–";
  const n = Number(value);
  const plus = sign && n > 0 ? "+" : "";
  if (unit === "AED") return plus + formatMoneyShort(n);
  if (unit === "%") return plus + formatPercent(n);
  if (unit === "pp") return plus + formatNumber(n.toFixed(1)) + " pp";
  if (unit === "days") return plus + formatNumber(n.toFixed(1)) + " days";
  if (unit) return plus + formatNumber(Number.isInteger(n) ? n : n.toFixed(1)) + " " + unit;
  return plus + formatNumber(Number.isInteger(n) ? n : n.toFixed(2));
}
