import { useState } from 'react';
import type { Source } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource, usePeople } from '../useData';
import { fromInput, toInput, unitWord } from '../lens/goal';
import { dateInput, draftTitle, ownerOptions, placeWords, validateRaiseTask, type RaiseTaskErrors } from './raiseTask';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'raiseTask' }>;

const FIGURE_SOURCES: Source[] = [{ kind: 'figure', label: 'The figure' }];

/**
 * Raise a Brain task from a figure (or from a signal on it). It first offers open tasks on the same figure and slice
 * ("Watch it instead"), and suggests the project, work area, owner and, where one exists, the target. The title
 * carries no figure; a target and a due date are required; "how we will know it is done" is drafted, or taken from a
 * playbook.
 */
export function RaiseTaskSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const { people } = usePeople();
  const slice = request.slice ?? 'Group';
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const kpi = kpis.data?.find((k) => k.id === w.data?.kpi);
  const draft = useDataResource(w.data ? `evidence:task-draft:${w.data.kpi}:${slice}:${request.signal ?? ''}` : null, () => repos.lens.taskDraft(w.data?.kpi ?? '', slice, request.signal));
  const playbooks = useDataResource('evidence:playbooks', () => repos.evidence.playbooks());
  const [edits, setEdits] = useState<Partial<{ title: string; project: string; area: string; owner: string; target: string; due: string; what: string; playbook: string }>>({});
  const [errors, setErrors] = useState<RaiseTaskErrors>({});
  const [busy, setBusy] = useState(false);

  const pb = playbooks.data?.find((p) => p.id === edits.playbook);
  const unit = kpi?.unit ?? 'count';
  const d = draft.data;
  const on = d?.slice ?? slice;
  const project = edits.project ?? d?.project ?? '';
  const areas = d?.projects.find((p) => p.id === project)?.areas ?? [];
  const owners = ownerOptions(d, people);
  const suggested = d?.target ?? kpi?.target;
  const f = {
    title: edits.title ?? d?.title ?? (kpi && draft.error ? draftTitle(kpi, slice) : ''),
    project,
    area: edits.area ?? (project === d?.project ? (d?.workArea ?? '') : ''),
    owner: edits.owner ?? d?.owner ?? owners[0]?.value ?? '',
    target: edits.target ?? toInput(suggested, unit),
    due: edits.due ?? dateInput(14),
    what: edits.what ?? pb?.what ?? (kpi ? `${kpi.label} on ${on === 'Group' ? 'the group' : on} reaches its target.` : ''),
  };
  const where: Source[] = pb?.where ?? FIGURE_SOURCES;
  const set = (k: keyof typeof edits, v: string) => setEdits((e) => ({ ...e, [k]: v }));

  const watchInstead = async (id: string) => {
    try {
      await repos.evidence.watchTask(id);
      toast.show(`You now watch ${id}`);
      onClose();
    } catch (e) {
      toast.error(e);
    }
  };
  const create = async () => {
    const errs = validateRaiseTask(f, unit);
    setErrors(errs);
    const target = fromInput(f.target, unit);
    if (Object.keys(errs).length || !w.data || target === undefined) return;
    setBusy(true);
    try {
      const t = await repos.evidence.raiseTask({
        title: f.title.trim(),
        kpi: w.data.kpi,
        slice: on,
        where: placeWords(d, f.project, f.area),
        ...(f.project ? { project: f.project } : {}),
        ...(f.area ? { workArea: f.area } : {}),
        owner: f.owner,
        target,
        ...(d ? { direction: d.direction } : {}),
        due: f.due,
        evidence: { what: f.what.trim(), where, draftedFrom: pb ? 'playbook' : 'figure' },
        ...(pb ? { playbook: pb.id } : {}),
        ...(request.room ? { room: request.room } : {}),
        ...(request.signal ? { signal: request.signal } : {}),
      });
      toast.show(`Task ${t.id} created in Brain`, { link: { label: 'Tracked tasks', to: dataPaths.tracked } });
      onClose();
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Raise a task from this figure"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy || !kpi || (!d && !draft.error)} onClick={() => void create()}>
            Create in Brain
          </Button>
        </>
      }
    >
      <div className="di-hint">
        <span className="di-small">Open tasks on the same figure and slice</span>
        {d?.open.length ? (
          d.open.map((t) => (
            <span key={t.id} className="di-row center tight" style={{ flexWrap: 'nowrap' }}>
              <span className="di-small di-muted">{t.id}</span>
              <span className="di-grow di-small">{t.title}</span>
              <Button size="sm" onClick={() => void watchInstead(t.id)}>
                Watch it instead
              </Button>
            </span>
          ))
        ) : (
          <span className="di-small di-muted">{d ? 'None. A new task is the right call.' : draft.error ? 'The open tasks could not be read just now.' : 'Looking…'}</span>
        )}
      </div>
      <TextField label="Title (names and direction, never a figure)" value={f.title} onChange={(e) => set('title', e.target.value)} error={errors.title} />
      <div className="di-grid di-g-2">
        <SelectField
          label="Project"
          value={f.project}
          onChange={(e) => setEdits((x) => ({ ...x, project: e.target.value, area: undefined }))}
          options={d?.projects.length ? d.projects.map((p) => ({ value: p.id, label: p.name })) : [{ value: '', label: 'Brain chooses the project' }]}
        />
        <SelectField label="Work area" value={f.area} disabled={!areas.length} onChange={(e) => set('area', e.target.value)} options={[{ value: '', label: areas.length ? 'No work area' : 'This project has none' }, ...areas.map((x) => ({ value: x.id, label: x.name }))]} />
        <SelectField label="Owner" value={f.owner} onChange={(e) => set('owner', e.target.value)} options={owners} hint="They see the figure on the task only where their access covers it." />
        <TextField type="date" label="Due" value={f.due} min={dateInput(0)} onChange={(e) => set('due', e.target.value)} error={errors.due} />
        <TextField label={`Target${kpi ? ` (${unitWord(unit)})` : ''}`} inputMode="decimal" value={f.target} onChange={(e) => set('target', e.target.value)} placeholder="Required" error={errors.target} hint={suggested !== undefined ? (request.signal ? 'From the line the signal crossed.' : 'From the plan or the objective on this figure.') : 'No plan or objective holds this figure: say where it should be.'} />
      </div>
      <div className="di-box pad">
        <h3>How we will know it is done (drafted, editable)</h3>
        <SelectField label="Use playbook" value={edits.playbook ?? ''} onChange={(e) => setEdits((x) => ({ ...x, playbook: e.target.value, what: undefined }))} options={[{ value: '', label: 'Brain’s draft from this figure' }, ...(playbooks.data ?? []).map((p) => ({ value: p.id, label: p.name }))]} />
        <TextArea label="What to look for" rows={2} value={f.what} onChange={(e) => set('what', e.target.value)} error={errors.what} />
        <span className="di-small di-muted">Where to look: {where.map((s) => s.label).join(' · ')}</span>
      </div>
    </Sheet>
  );
}
