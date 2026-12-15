import { Volume2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { AskAnswer } from '../../features/data/types';
import { Button } from '../common/Button';
import { Tag } from '../common/Tag';
import { AnswerCard } from '../sheets/AnswerCard';
import { onVoices, say, speaksHere } from './speech';

/** An answer in full: the card as it came, then what it rests on. Nothing here works out or rewrites a figure. */
export function Answer({ answer }: { answer: AskAnswer }) {
  const [speaks, setSpeaks] = useState(speaksHere);
  useEffect(() => onVoices(() => setSpeaks(speaksHere())), []);
  const { signoff, source, load, spoken } = answer;
  return (
    <>
      <AnswerCard card={answer} />
      {signoff || load || source ? (
        <div className="di-row center tight di-ask-src">
          {signoff?.state === 'certified' ? <Tag tone="green">Signed off by finance</Tag> : signoff && !answer.note.includes(signoff.label) ? <Tag tone="amber">{signoff.label}</Tag> : null}
          <span className="di-small di-muted">
            {[source ? `Owner ${source.owner}` : '', load ? `load of ${load.label}` : ''].filter(Boolean).join(' · ')}
          </span>
        </div>
      ) : null}
      {answer.paragraphs?.map((p) => (
        <p key={p} className="di-small">
          {p}
        </p>
      ))}
      {answer.tables?.map((t, i) => (
        <div className="di-tw" key={t.title ?? i}>
          <table className="di-table">
            <caption className={t.title ? 'di-small di-muted di-ask-cap' : 'di-sr'}>{t.title ?? 'The rows behind the answer'}</caption>
            <thead>
              <tr>
                {t.columns.map((c) => (
                  <th key={c} scope="col">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {t.rows.map((r) => (
                <tr key={r.join('|')}>
                  {r.map((v, n) => (
                    <td key={t.columns[n]} className={/^-?(AED )?[\d,.]+%?$/.test(v) ? 'r di-num' : undefined}>
                      {v}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          {t.total > t.rows.length ? <p className="di-note">The first {t.rows.length} rows are shown.</p> : null}
        </div>
      ))}
      {answer.caveats?.map((c) => (
        <p key={c} className="di-note">
          {c}
        </p>
      ))}
      {source && answer.kind !== 'definition' ? (
        <details className="di-ask-def">
          <summary>What this figure means</summary>
          <p className="di-small">
            {source.definition} {source.formula}.
          </p>
        </details>
      ) : null}
      {spoken ? (
        <div className="di-row center tight di-ask-say">
          <span className="di-small di-muted di-grow">{spoken}</span>
          {speaks ? (
            <Button size="sm" variant="ghost" icon={<Volume2 size={14} aria-hidden="true" />} onClick={() => say(spoken)}>
              Hear it
            </Button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
