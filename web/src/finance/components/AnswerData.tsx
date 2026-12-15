/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { useState } from "react";
import type { Dataset } from "../lib/contracts";
import { formatCell } from "../lib/format";
import { columnHeader } from "./common";
import { EmptyState } from "./common";

export function isSingleMetric(dataset: Dataset): boolean {
  return (
    dataset.rows.length === 1 &&
    dataset.columns.filter((column) => dataset.column_metadata[column]?.numeric).length === 1
  );
}

/** A compact reading of an answer's rows; the evidence below keeps the full table. */
export function AnswerData({ dataset }: { dataset: Dataset }) {
  const [expanded, setExpanded] = useState(false);
  const value = (row: Dataset["rows"][number], column: string) =>
    formatCell(row[column], column, dataset.column_metadata[column]);
  if (!dataset.rows.length) return <EmptyState title="No rows">Nothing matches this question on this load.</EmptyState>;
  if (isSingleMetric(dataset)) {
    const measure = dataset.columns.find((column) => dataset.column_metadata[column]?.numeric)!;
    const row = dataset.rows[0];
    return (
      <div className="answer-metric" aria-label={columnHeader(dataset, measure)}>
        <span>{columnHeader(dataset, measure)}</span>
        <strong>{value(row, measure)}</strong>
        {dataset.columns
          .filter((column) => column !== measure)
          .map((column) => (
            <span key={column}>
              {columnHeader(dataset, column)}: {value(row, column)}
            </span>
          ))}
      </div>
    );
  }
  const rows = expanded ? dataset.rows : dataset.rows.slice(0, 8);
  return (
    <section className="answer-records" aria-label="Results list">
      <ul>
        {rows.map((row, index) => (
          <li key={index}>
            <span className="record-number">{index + 1}</span>
            <dl>
              {dataset.columns.map((column) => (
                <div key={column}>
                  <dt>{columnHeader(dataset, column)}</dt>
                  <dd>{value(row, column)}</dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>
      {dataset.rows.length > 8 && (
        <button className="link-button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer" : `Show all ${dataset.rows.length}`}
        </button>
      )}
    </section>
  );
}
