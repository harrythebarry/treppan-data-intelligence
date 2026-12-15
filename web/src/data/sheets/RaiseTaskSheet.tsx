import { useState } from 'react';
import type { Source } from '../../features/data/types';
import { Button } from '../common/Button';
import { SelectField, TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { useDataResource, usePeople } from '../useData';
import { fmt } from '../widgets/format';
import { draftTitle, validateRaiseTask, type RaiseTaskErrors } from './raiseTask';
import type { SheetRequest } from './useSheets';

type Req = Extract<SheetRequest, { type: 'raiseTask' }>;

const FIGURE_SOURCES: Source[] = [{ kind: 'figure', label: 'The figure' }];

/**
 * Raise a Brain task from a figure. It first offers open tasks on the same figure and slice ("Watch it instead");
 * the title carries no figure; a target is required; "how we will know it is done" is drafted, or taken from a playbook.
 */
export function RaiseTaskSheet({ request, onClose }: { request: Req; onClose: () => void }) {
  const repos = useRepos();
  const toast = useToast();
  const { people } = usePeople();
  const slice = request.slice ?? 'Group';
  const w = useDataResource(`widget:${request.widget}`, () => repos.figures.widget(request.widget));
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const kpi = kpis.data?.find((k) => k.id === w.data?.kpi);
  const open = useDataResource(w.data ? `evidence:on-figure:${w.data.kpi}:${slice}` : null, () => repos.evidence.tasksOnFigure(w.data?.kpi ?? '', slice));
  const playbooks = useDataResource('evidence:playbooks', () => repos.evidence.playbooks());
  const [edits, setEdits] = useState<Partial<{ title: string; where: string; owner: string; target: string; due: string; what: string; playbook: string }>>({});
  const [errors, setErrors] = useState<RaiseTaskErrors>({});
  const [busy, setBusy] = useState(false);

  const pb = playbooks.data?.find((p) => p.id === edits.playbook);
  const f = {
    title: edits.title ?? (kpi ? draftTitle(kpi, slice) : ''),
    where: edits.where ?? (slice === 'Group' ? 'Finance operations' : `${slice} › Sales and collections`),
    owner: edits.owner ?? people.find((p) => p.id !== 'rania')?.id ?? '',
    target: edits.target ?? (kpi?.target !== undefined ? String(kpi.target) : ''),
    due: edits.due ?? '',
    what: edits.what ?? pb?.what ?? (kpi ? `${kpi.label} on ${slice === 'Group' ? 'the group' : slice} reaches its target.` : ''),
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
    const errs = validateRaiseTask(f);
    setErrors(errs);
    if (Object.keys(errs).length || !w.data) return;
    setBusy(true);
    try {
      const t = await repos.evidence.raiseTask({
        title: f.title.trim(),
        kpi: w.data.kpi,
        slice,
        where: f.where,
        owner: f.owner,
        target: Number(f.target.replace(/[%,\s]/g, '')),
        due: f.due || 'No date',
        evidence: { what: f.what.trim(), where, draftedFrom: pb ? 'playbook' : 'figure' },
        ...(pb ? { playbook: pb.id } : {}),
        ...(request.room ? { room: request.room } : {}),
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
          <Button variant="primary" disabled={busy || !kpi} onClick={() => void create()}>
            Create in Brain
          </Button>
        </>
      }
    >
      <div className="di-hint">
        <span className="di-small">Open tasks on the same figure and slice</span>
        {open.data?.length ? (
          open.data.map((t) => (
            <span key={t.id} className="di-row center tight" style={{ flexWrap: 'nowrap' }}>
              <span className="di-small di-muted">{t.id}</span>
              <span className="di-grow di-small">{t.title}</span>
              <Button size="sm" onClick={() => void watchInstead(t.id)}>
                Watch it instead
              </Button>
            </span>
          ))
        ) : (
          <span className="di-small di-muted">{open.loading ? 'Looking…' : 'None. A new task is the right call.'}</span>
        )}
      </div>
      <TextField label="Title (names and direction, never a figure)" value={f.title} onChange={(e) => set('title', e.target.value)} error={errors.title} />
      <div className="di-grid di-g-2">
        <TextField label="Where" value={f.where} onChange={(e) => set('where', e.target.value)} />
        <SelectField label="Owner" value={f.owner} onChange={(e) => set('owner', e.target.value)} options={people.map((p) => ({ value: p.id, label: p.name }))} />
        <TextField label={`Target${kpi ? ` (${kpi.unit === 'pct' ? '%' : kpi.unit === 'aed' ? 'AED' : kpi.unit})` : ''}`} inputMode="decimal" value={f.target} onChange={(e) => set('target', e.target.value)} placeholder="Required" error={errors.target} hint={kpi?.target !== undefined ? `The KPI’s target is ${fmt(kpi.target, kpi.unit)}` : undefined} />
        <TextField label="Due" value={f.due} onChange={(e) => set('due', e.target.value)} placeholder="For example 12 Dec" />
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
