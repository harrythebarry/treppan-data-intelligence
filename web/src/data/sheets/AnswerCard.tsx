import type { AnswerCard as Card, Route } from '../../features/data/types';
import { Tag } from '../common/Tag';

const ROUTE: Record<Route, { label: string; tone: 'green' | 'amber' | 'red' }> = {
  certified: { label: 'Certified', tone: 'green' },
  composed: { label: 'Composed', tone: 'amber' },
  exploratory: { label: 'Exploratory', tone: 'red' },
};

/** The one answer card: how it was reached (Certified, Composed or Exploratory), the figure, and a sentence. */
export function AnswerCard({ card }: { card: Card }) {
  const r = ROUTE[card.route];
  return (
    <div className="di-answer" role="group" aria-label={`${r.label} answer: ${card.title}`}>
      <span className="di-row center tight">
        <Tag tone={r.tone}>{r.label}</Tag>
        <span className="di-small di-muted">{card.title}</span>
      </span>
      <span className="di-v di-num">{card.value}</span>
      <span className="di-small">{card.note}</span>
    </div>
  );
}
