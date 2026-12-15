import { useState } from 'react';
import type { AdminLoad, RefreshSchedule, ScheduleEntry } from '../../features/data/types';
import { Button } from '../common/Button';
import { EmptyState } from '../common/EmptyState';
import { Checkbox, SelectField, TextField } from '../common/Field';
import { Tag } from '../common/Tag';
import { useRepos } from '../context';
import { LoadError } from '../evidence/LoadError';
import { whenLabel } from '../evidence/labels';
import { usePageTitle } from '../layout/pageTitle';
import { useDataResource } from '../useData';
import { AdminPanel } from './AdminPanel';
import { ReasonAction } from './ReasonAction';

const EVERY: { value: RefreshSchedule; label: string }[] = [
  { value: 'manual', label: 'Only when started by hand' },
  { value: 'hourly', label: 'Every hour' },
  { value: 'daily', label: 'Every day' },
  { value: 'weekly', label: 'Every Monday' },
];

/**
 * Loads and schedule: every load with its date and how its controls went, activating a different load (with a reason),
 * and when each connection refreshes the data.
 */
export function LoadsPage() {
  usePageTitle('Loads and schedule');
  const { access } = useRepos();
  const loads = useDataResource('admin:loads', () => access.loads());
  const schedule = useDataResource('admin:schedule', () => access.schedule());
  const [open, setOpen] = useState<string | null>(null);
  const refresh = () => {
    void loads.reload();
    void schedule.reload();
  };
  return (
    <>
      <AdminPanel current="loads" />
      <main className="di-main" id="di-main">
        <div className="di-page">
          <h1>Loads and schedule</h1>
          <p className="di-muted">A load is one dated copy of the source data. The active load is the one every figure is read from. Activating another is audited.</p>
          <section className="di-card" aria-label="Loads">
            {loads.error ? (
              <div className="di-ev-qpad">
                <LoadError error={loads.error} onRetry={() => void loads.reload()} what="Loads" />
              </div>
            ) : !loads.data ? (
              <div className="di-skel" style={{ height: 160, margin: 12 }} aria-hidden="true" />
            ) : loads.data.length ? (
              <ul className="di-list">
                {loads.data.map((l) => (
                  <LoadItem key={l.id} l={l} open={open === l.id} onOpen={() => setOpen(open === l.id ? null : l.id)} onDone={() => { setOpen(null); refresh(); }} />
                ))}
              </ul>
            ) : (
              <EmptyState title="No load yet">Loads appear here when the first extract is imported.</EmptyState>
            )}
          </section>
          <section className="di-card" aria-label="Refresh schedule">
            <div className="di-cardhead">
              <h2 className="di-grow">Refresh schedule</h2>
            </div>
            {schedule.error ? (
              <div className="di-ev-qpad">
                <LoadError error={schedule.error} onRetry={() => void schedule.reload()} what="The schedule" />
              </div>
            ) : !schedule.data ? (
              <div className="di-skel" style={{ height: 80, margin: 12 }} aria-hidden="true" />
            ) : schedule.data.length ? (
              <ul className="di-list">
                {schedule.data.map((s) => (
                  <ScheduleItem key={s.id} s={s} onDone={refresh} />
                ))}
              </ul>
            ) : (
              <EmptyState title="No connections">Add a source in Sources, then set when it refreshes.</EmptyState>
            )}
          </section>
        </div>
      </main>
    </>
  );
}

function LoadItem({ l, open, onOpen, onDone }: { l: AdminLoad; open: boolean; onOpen: () => void; onDone: () => void }) {
  const { access } = useRepos();
  const controls = useDataResource(open ? `admin:controls:${l.id}` : null, () => access.loadControls(l.id));
  const failed = l.controlsTotal !== null && l.controlsPassed !== null && l.controlsPassed < l.controlsTotal;
  return (
    <li className="di-li di-ad-load">
      <div className="di-row center di-ad-loadhead">
        <div className="di-grow di-stack" style={{ gap: 2 }}>
          <b>
            {l.label} {l.active ? <Tag tone="green">Active</Tag> : null} {l.sample ? <Tag>Sample data</Tag> : null}
          </b>
          <span className="di-small di-muted">
            Loaded {whenLabel(l.loadedAt)} · {l.controlsPassed ?? '–'} of {l.controlsTotal ?? '–'} controls passed
            {l.watchItems ? ` · ${l.watchItems} source change${l.watchItems === 1 ? '' : 's'}` : ''}
          </span>
        </div>
        {failed ? <Tag tone="amber">Controls failed</Tag> : null}
        <Button onClick={onOpen} aria-expanded={open}>
          {open ? 'Close' : l.active ? 'Controls' : 'Controls and activate'}
        </Button>
      </div>
      {open ? (
        <div className="di-stack" style={{ marginTop: 8 }}>
          {controls.error ? (
            <LoadError error={controls.error} onRetry={() => void controls.reload()} what="Controls" />
          ) : !controls.data ? (
            <div className="di-skel" style={{ height: 60 }} aria-hidden="true" />
          ) : (
            <ul className="di-list">
              {controls.data.map((c) => (
                <li key={c.id} className="di-li">
                  <span className="di-grow">
                    {c.label} <span className="di-small di-muted">{c.source}</span>
                  </span>
                  <Tag tone={c.status === 'pass' ? 'green' : 'amber'}>{c.status === 'pass' ? 'Passed' : 'Failed'}</Tag>
                </li>
              ))}
            </ul>
          )}
          {l.active ? null : <ReasonAction label={`Activate ${l.label}`} done={`${l.label} is now the active load`} run={(reason) => access.activateLoad(l.id, reason)} onDone={onDone} />}
        </div>
      ) : null}
    </li>
  );
}

function ScheduleItem({ s, onDone }: { s: ScheduleEntry; onDone: () => void }) {
  const { access } = useRepos();
  const [every, setEvery] = useState<RefreshSchedule>(s.schedule);
  const [time, setTime] = useState(s.scheduleTime);
  const [enabled, setEnabled] = useState(s.enabled);
  return (
    <li className="di-li di-ad-load">
      <div className="di-stack" style={{ gap: 2 }}>
        <b>{s.name}</b>
        <span className="di-small di-muted">
          {s.connectorName ?? s.connector} · {s.enabled ? (s.nextRunAt ? `next ${whenLabel(s.nextRunAt)}` : 'by hand') : 'switched off'}
          {s.lastRunAt ? ` · last ${whenLabel(s.lastRunAt)}` : ''}
        </span>
      </div>
      <ReasonAction label="Save schedule" done="Schedule saved" onDone={onDone} run={(reason) => access.setSchedule(s.id, { schedule: every, scheduleTime: time, enabled }, reason)}>
        <SelectField label="Refresh" value={every} onChange={(e) => setEvery(e.target.value as RefreshSchedule)} options={EVERY} />
        <TextField label="At" type="time" value={time} onChange={(e) => setTime(e.target.value)} disabled={every === 'manual' || every === 'hourly'} />
        <Checkbox label="On" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
      </ReasonAction>
    </li>
  );
}
