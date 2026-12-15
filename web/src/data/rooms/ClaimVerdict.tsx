import type { MessageCheck, Tone } from '../../features/data/types';
import { Tag } from '../common/Tag';

const TONE: Record<NonNullable<MessageCheck['verdict']>, Tone> = {
  supported: 'green',
  partly_supported: 'amber',
  contradicted: 'red',
  inconclusive: 'gray',
  not_testable: 'gray',
  explained: 'blue',
};
/** Verdicts that settle a claim: the message that states it is released, whichever way it went. */
const SETTLED: readonly MessageCheck['verdict'][] = ['supported', 'partly_supported', 'contradicted', 'explained'];

/** What checking a message's statement against the data found. Code decides it; nothing here is a person's opinion. */
export function ClaimVerdict({ check }: { check: MessageCheck }) {
  if (check.state === 'checking') {
    return (
      <p className="di-small di-muted di-room-check" role="status">
        Checking this statement against the data. The result appears here.
      </p>
    );
  }
  if (check.state === 'failed') {
    return (
      <p className="di-small di-muted di-room-check">
        <Tag tone="gray">Not checked</Tag> {check.why ?? 'The check did not finish.'}
      </p>
    );
  }
  if (check.hidden) {
    return <p className="di-small di-muted di-room-check">Checked against figures outside your data access, so the result is not shown to you.</p>;
  }
  const one = check.findings?.length === 1;
  return (
    <div className="di-room-check" role="group" aria-label="Checked against the data">
      <span className="di-row center tight">
        <Tag tone={check.verdict ? TONE[check.verdict] : 'gray'}>{check.label ?? 'Checked'}</Tag>
        <span className="di-small di-muted">Checked against the data{check.load ? `, load of ${check.load.label}` : ''}</span>
      </span>
      {check.why && !SETTLED.includes(check.verdict) ? <span className="di-small">{check.why}</span> : null}
      {check.findings?.length ? (
        <ul className="di-room-findings">
          {check.findings.map((f, i) => (
            <li key={`${i}:${f.text}`} className="di-small">
              {one ? null : <b>{f.label}. </b>}
              {f.text}
            </li>
          ))}
        </ul>
      ) : null}
      {check.caveats?.map((c) => (
        <span key={c} className="di-note">
          {c}
        </span>
      ))}
    </div>
  );
}
