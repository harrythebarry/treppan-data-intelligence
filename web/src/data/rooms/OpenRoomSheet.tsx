import { useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { describeError, isDataError } from '../../features/data/errors';
import { withoutFigures } from '../../features/data/access';
import type { Case, Kpi, Room, Signal } from '../../features/data/types';
import { Button } from '../common/Button';
import { Checkbox, SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource, usePeople } from '../useData';
import { FIGURE_IN_TITLE, figureTitle, isClosed, titleHasFigure, type OpenFrom, type OpenRoomStart } from './rules';

/**
 * Open a room from a figure, a Data Lens signal, an Evidence case, or blank. Every room declares its data scope (the
 * figure its shared chart draws; a case's task gives it); a room from a signal suggests the signal's owner as a member.
 * An open room on the same figure and slice is offered first.
 */
export function OpenRoomSheet({ start, onClose }: { start: OpenRoomStart; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const { sees, can, me, access } = usePersona();
  const { nameOf } = usePeople();
  const kpis = useDataResource('kpis', () => repos.figures.kpis(), { maxAge: 5 * 60_000 });
  const dims = useDataResource('dimensions', () => repos.figures.dimensions(), { maxAge: 5 * 60_000 });
  const signals = useDataResource(can('lens') ? 'rooms:signals' : null, () => repos.lens.signals({ state: 'open' }));
  const mine = useDataResource('rooms:all', () => repos.rooms.list());
  const cases = useDataResource(can('evidence') ? 'rooms:cases' : null, () => repos.evidence.cases('all'));

  const [from, setFrom] = useState<OpenFrom>(start.from);
  const [kpiId, setKpiId] = useState(start.kpi ?? '');
  const [slice, setSlice] = useState<string | null>(start.slice ?? null);
  const [signalId, setSignalId] = useState(start.signal ?? '');
  const [caseId, setCaseId] = useState(start.case ?? '');
  const [title, setTitle] = useState<string | null>(null);
  const [description, setDescription] = useState('');
  const [inviteOwner, setInviteOwner] = useState(true);
  const [errors, setErrors] = useState<{ title?: string; figure?: string; case?: string }>({});
  const [busy, setBusy] = useState(false);

  const slices = useMemo(() => ['Group', ...(dims.data?.companies ?? []).filter((n) => n !== 'Group'), ...(dims.data?.projects.map((p) => p.name) ?? [])], [dims.data]);
  const visibleKpis = useMemo(() => (kpis.data ?? []).filter((k) => slices.some((s) => sees(k, s))), [kpis.data, slices, sees]);
  const signal: Signal | undefined = signals.data?.find((s) => s.id === signalId) ?? (from === 'signal' ? signals.data?.[0] : undefined);
  const kase: Case | undefined = from === 'case' ? (cases.data?.find((c) => c.id === caseId) ?? cases.data?.[0]) : undefined;
  /* A case about a tracked task takes the task's figure and slice as the room's data scope. */
  const caseTask = kase?.task ? access?.tracked.find((t) => t.id === kase.task) : undefined;
  const caseKpi = caseTask && visibleKpis.some((k) => k.id === caseTask.kpi) ? caseTask.kpi : undefined;
  const kpi: Kpi | undefined = (kpis.data ?? []).find((k) => k.id === (from === 'signal' ? signal?.kpi : kpiId || caseKpi)) ?? (from !== 'signal' ? visibleKpis[0] : undefined);
  const sliceOptions = kpi ? slices.filter((s) => sees(kpi, s)) : slices;
  const wanted = slice ?? (from === 'case' && caseKpi ? caseTask?.slice : undefined) ?? 'Group';
  const sliceNow = from === 'signal' ? (signal?.slice ?? 'Group') : sliceOptions.includes(wanted) ? wanted : (sliceOptions[0] ?? 'Group');
  const caseTitle = kase ? withoutFigures(kase.subject.replace(/[“”"]/g, '')).replace(/\s+(is|are|at|of|to|by)$/i, '') : '';
  const draft = from === 'signal' ? (signal?.headline ?? '') : from === 'figure' && kpi ? figureTitle(kpi.label, sliceNow) : from === 'case' ? caseTitle : '';
  const t = title ?? draft;
  const labels = (kpis.data ?? []).map((k) => k.label);
  const existing: Room | undefined = kpi ? mine.data?.find((r) => !isClosed(r) && r.kpi === kpi.id && r.slice === sliceNow) : undefined;

  const submit = async () => {
    const errs: typeof errors = {};
    if (!t.trim()) errs.title = 'Say what the room is about.';
    else if (titleHasFigure(t, labels)) errs.title = FIGURE_IN_TITLE;
    if (!kpi) errs.figure = from === 'signal' ? 'Choose a signal.' : 'Choose the figure the room discusses.';
    if (from === 'case' && !kase) errs.case = 'Choose a case.';
    setErrors(errs);
    if (errs.title || errs.figure || errs.case || !kpi) return;
    setBusy(true);
    try {
      const subject: Room['subject'] =
        from === 'signal' && signal ? { kind: 'signal', ref: signal.id } : from === 'case' && kase ? { kind: 'case', ref: kase.id } : from === 'figure' ? { kind: 'figure', ref: kpi.id } : { kind: 'blank', ref: '' };
      const room = await repos.rooms.create({ title: t.trim(), ...(description.trim() ? { description: description.trim() } : {}), subject, kpi: kpi.id, slice: sliceNow });
      let note = '';
      if (from === 'signal' && signal && inviteOwner && signal.owner !== me?.id) {
        try {
          await repos.rooms.addMember(room.id, signal.owner);
          note = `. ${nameOf(signal.owner)}, the signal’s owner, was invited`;
        } catch (e) {
          note = `. ${describeError(e)}`;
        }
      }
      toast.show(`Room opened${note}`);
      onClose();
      navigate(dataPaths.room(room.id));
    } catch (e) {
      if (isDataError(e, 'figure_in_title')) setErrors({ title: FIGURE_IN_TITLE });
      else if (isDataError(e, 'out_of_scope')) setErrors({ figure: describeError(e) });
      else toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  const fromOptions: { id: OpenFrom; label: string; hint: string; disabled?: boolean }[] = [
    { id: 'figure', label: 'A figure', hint: 'A KPI on the group or a project' },
    { id: 'signal', label: 'A Data Lens signal', hint: can('lens') ? 'An open finding; its owner is suggested as a member' : 'Needs Data Lens', disabled: !can('lens') },
    { id: 'case', label: 'An Evidence case', hint: can('evidence') ? 'A case you can open; its task’s figure is the data scope' : 'Needs Evidence Intelligence', disabled: !can('evidence') },
    { id: 'blank', label: 'Blank', hint: 'Your own title; you still declare the figure it is about' },
  ];

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Open a Dataroom"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || kpis.loading} onClick={() => void submit()}>
            Open room
          </Button>
        </>
      }
    >
      <fieldset className="di-box di-fieldset" style={{ gap: 0 }}>
        <legend className="di-sr">Start from</legend>
        {fromOptions.map((o) => (
          <label key={o.id} className={`di-opt${o.disabled ? ' dis' : ''}`}>
            <input
              type="radio"
              name="room-from"
              value={o.id}
              checked={from === o.id}
              disabled={o.disabled}
              onChange={() => {
                setFrom(o.id);
                setTitle(null);
                setErrors({});
              }}
            />
            <span className="di-grow">
              {o.label}
              <span className="di-small di-muted" style={{ display: 'block' }}>
                {o.hint}
              </span>
            </span>
          </label>
        ))}
      </fieldset>

      {from === 'signal' ? (
        <SelectField
          label="Signal"
          value={signal?.id ?? ''}
          onChange={(e) => {
            setSignalId(e.target.value);
            setTitle(null);
          }}
          options={(signals.data ?? []).length ? (signals.data ?? []).map((s) => ({ value: s.id, label: s.headline })) : [{ value: '', label: signals.loading ? 'Loading signals…' : 'No open signals' }]}
          error={errors.figure}
        />
      ) : (
        <>
          {from === 'case' ? (
            <SelectField
              label="Case"
              value={kase?.id ?? ''}
              onChange={(e) => {
                setCaseId(e.target.value);
                setKpiId('');
                setSlice(null);
                setTitle(null);
              }}
              options={(cases.data ?? []).length ? (cases.data ?? []).map((c) => ({ value: c.id, label: c.subject })) : [{ value: '', label: cases.loading ? 'Loading cases…' : 'No case you can open' }]}
              error={errors.case}
            />
          ) : null}
          <div className="di-grid di-g-2">
            <SelectField
              label={from === 'blank' || from === 'case' ? 'Figure it is about (its data scope)' : 'Figure'}
              value={kpi?.id ?? ''}
              onChange={(e) => {
                setKpiId(e.target.value);
                setTitle(null);
              }}
              options={visibleKpis.length ? visibleKpis.map((k) => ({ value: k.id, label: k.label })) : [{ value: '', label: kpis.loading ? 'Loading…' : 'No figure in your access' }]}
              error={errors.figure}
            />
            <SelectField
              label="Slice"
              value={sliceNow}
              onChange={(e) => {
                setSlice(e.target.value);
                setTitle(null);
              }}
              options={sliceOptions.map((s) => ({ value: s, label: s }))}
            />
          </div>
        </>
      )}
      {from === 'signal' && signal && signal.owner !== me?.id ? <Checkbox label={`Invite ${nameOf(signal.owner)}, the signal’s owner`} checked={inviteOwner} onChange={(e) => setInviteOwner(e.target.checked)} /> : null}

      {existing ? (
        <div className="di-hint">
          <span className="di-small">A room on this figure is already open:</span>
          <Link to={dataPaths.room(existing.id)} onClick={onClose}>
            {existing.title}
          </Link>
        </div>
      ) : null}

      <TextField label="Title (names and directions, never a figure)" value={t} onChange={(e) => setTitle(e.target.value)} error={errors.title} placeholder="What the room is about" />
      <TextArea label="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} rows={2} />
      <p className="di-note">Members are checked against the room’s data scope when invited. Everyone sees the shared chart on the same load.</p>
    </Sheet>
  );
}
