import { CalendarDays, ChartLine, ChevronLeft, ChevronRight, Link2, Paperclip } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { isClosed } from '../../../features/data/evidence.gate';
import { inBrain, liveEvidence } from '../../../features/data/http/evidence';
import { Tag } from '../../common/Tag';
import { useToast } from '../../common/toast';
import { useRepos } from '../../context';
import { usePageTitle } from '../../layout/pageTitle';
import { dataPaths } from '../../paths';
import { usePersona } from '../../persona/usePersona';
import { useDataResource, usePeople } from '../../useData';
import { Avatar } from '../Avatar';
import { EvidencePanel } from '../EvidencePanel';
import { InsideLink } from '../InsideLink';
import { insidePath } from '../insidePath';
import { dayLabel, daysLate, PRIORITY, TASK_STATE } from '../labels';
import { LoadError } from '../LoadError';
import { useReturnFocus } from '../useReturnFocus';
import { ActivityPane } from './ActivityPane';
import { DescriptionSheet } from './DescriptionSheet';
import { GateSection } from './GateSection';
import { GateSheet } from './GateSheet';
import { KpiRow } from './KpiRow';
import { KpiTagSheet } from './KpiTagSheet';
import { Section } from './Section';

type SheetKind = null | 'kpi' | 'gate' | 'desc';

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="di-dpr">
      <div className="di-dpr-l">{label}</div>
      <div className="di-dpr-v">{children}</div>
    </div>
  );
}

/**
 * A Brain task as the Data app shows it, laid out like Brain's task panel: a header (key, project, previous / next,
 * copy link), the main column (chips, title, Properties with the KPI tag, Description, Subtasks, Linked tasks, the
 * Evidence gate, Attachments) and the Activity column (comments with data, all activity).
 * Its owner, raiser and watchers open it; others are told it is not here.
 * On the data engine Brain holds the task: this page then shows only its figure and its evidence, and opens the rest there.
 */
export function TaskPage() {
  const { ref = '' } = useParams();
  const { evidence } = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const { mayUse } = usePersona();
  const { nameOf, personOf } = usePeople();
  const task = useDataResource(`evidence:task:${ref}`, () => evidence.task(ref));
  const list = useDataResource('evidence:tasks', () => evidence.tasks());
  const desc = useDataResource(task.data ? `evidence:desc:${ref}` : null, () => evidence.evidenceDescription(ref));
  const caseId = task.data?.caseId;
  const kase = useDataResource(caseId && mayUse('evidence') ? `evidence:case:${caseId}` : null, () => evidence.getCase(caseId ?? ''));
  const [sheet, setSheetState] = useState<SheetKind>(null);
  /* The sheets are mounted only while open: focus goes back to the button that opened one when it closes. */
  const sheetFocus = useReturnFocus();
  const setSheet = (next: SheetKind) => {
    if (next) sheetFocus.remember();
    else sheetFocus.restore();
    setSheetState(next);
  };
  const [now] = useState(() => Date.now());
  const t = task.data;
  const live = t ? inBrain(t) : null;
  usePageTitle(t && !live ? t.id : 'Task');

  const keys = (list.data ?? []).map((x) => x.id);
  const i = keys.indexOf(ref);
  const prev = i > 0 ? keys[i - 1] : undefined;
  const next = i >= 0 && i < keys.length - 1 ? keys[i + 1] : undefined;

  /* J / K (or the arrow keys) step through the tasks, as in Brain; not while typing. */
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (sheet || e.metaKey || e.ctrlKey || e.altKey || (el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)))) return;
      if (document.querySelector('[role="dialog"],[role="alertdialog"]')) return;
      const to = e.key === 'j' || e.key === 'ArrowRight' ? next : e.key === 'k' || e.key === 'ArrowLeft' ? prev : undefined;
      if (to) {
        e.preventDefault();
        navigate(dataPaths.evidenceTask(to));
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [prev, next, navigate, sheet]);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${dataPaths.evidenceTask(ref)}`);
      toast.show('Link copied');
    } catch {
      toast.show('Copy the address from the address bar', { tone: 'error' });
    }
  };

  if (task.error) {
    return (
      <>
        <EvidencePanel current="task" />
        <main className="di-main" id="di-main">
          <div className="di-page">
            <h1>{liveEvidence(evidence) ? 'Task' : `Task ${ref}`}</h1>
            <div className="di-card pad">
              <LoadError error={task.error} onRetry={() => void task.reload()} what="This task" />
            </div>
          </div>
        </main>
      </>
    );
  }
  if (!t) {
    return (
      <main className="di-main" id="di-main" aria-busy="true">
        <div className="di-page">
          <div className="di-skel" style={{ width: 260, height: 22 }} />
          <div className="di-skel" style={{ height: 320 }} />
        </div>
      </main>
    );
  }

  const closed = isClosed(t.state);
  const late = daysLate(t.due, now, closed);
  const st = TASK_STATE[t.state];
  const done = t.subtasks.filter((s) => s.done).length;
  const person = (id: string) => (
    <span className="di-prop">
      <Avatar id={id} person={personOf(id)} />
      <span>{nameOf(id)}</span>
    </span>
  );

  return (
    <>
      <EvidencePanel current="task" />
      <main className="di-main di-dp" id="di-main">
        <header className="di-dp-h">
          {live ? null : <span className="di-dp-key">{t.id}</span>}
          <span className="di-dp-meta">
            <span className="di-ptile" aria-hidden="true">
              {t.project.slice(0, 1)}
            </span>
            <span>{t.project}</span>
          </span>
          <span className="di-grow" />
          <span className="di-dp-nav">
            <button type="button" className="di-iconbtn" disabled={!prev} aria-label="Previous task" title="Previous task (K)" onClick={() => prev && navigate(dataPaths.evidenceTask(prev))}>
              <ChevronLeft size={16} aria-hidden="true" />
            </button>
            <span className="di-dp-pos di-num">{i >= 0 ? `${i + 1} of ${keys.length}` : ''}</span>
            <button type="button" className="di-iconbtn" disabled={!next} aria-label="Next task" title="Next task (J)" onClick={() => next && navigate(dataPaths.evidenceTask(next))}>
              <ChevronRight size={16} aria-hidden="true" />
            </button>
          </span>
          <button type="button" className="di-iconbtn" aria-label="Copy link" title="Copy link" onClick={() => void copy()}>
            <Link2 size={16} aria-hidden="true" />
          </button>
        </header>
        <div className="di-dp-g">
          <div className="di-dp-m">
            <div className="di-row center tight">
              <span className="di-dp-type">Task</span>
              <Tag tone={st.tone}>{st.label}</Tag>
              {t.kpi?.visible ? (
                <span className="di-prop sm">
                  <ChartLine size={13} aria-hidden="true" />
                  <span>{t.kpi.label}</span>
                </span>
              ) : null}
              {mayUse('evidence') || live ? (
                <Link className="di-small" to={dataPaths.tracked}>
                  Tracked tasks
                </Link>
              ) : null}
            </div>
            <h1 className="di-dp-title">{t.title}</h1>

            <Section title="Properties">
              <div className="di-dp-props">
                <Row label="Status">
                  <Tag tone={st.tone}>{st.label}</Tag>
                </Row>
                <Row label="Due date">
                  <span className={`di-prop${late ? ' hot' : ''}`}>
                    <CalendarDays size={14} aria-hidden="true" />
                    <span>{dayLabel(t.due)}</span>
                  </span>
                  {late ? <span className="di-dpr-n hot">{late === 1 ? '1 day overdue' : `${late} days overdue`}</span> : null}
                </Row>
                {live ? null : (
                  <Row label="Priority">
                    <span className="di-prop">{PRIORITY[t.priority]}</span>
                  </Row>
                )}
                <Row label="Assignee">{t.owner ? person(t.owner) : <span className="di-dpr-n">Nobody</span>}</Row>
                <Row label="Requested by">{t.raiser ? person(t.raiser) : <span className="di-dpr-n">Not recorded</span>}</Row>
                <Row label="Watchers">{t.watchers.length ? t.watchers.map((w) => <span key={w}>{person(w)}</span>) : <span className="di-dpr-n">None</span>}</Row>
                <Row label="Project">
                  <span className="di-prop">{t.project}</span>
                </Row>
                <Row label="Work area">{t.area ? <span className="di-prop">{t.area}</span> : <span className="di-dpr-n">None</span>}</Row>
                {live ? null : (
                  <Row label="Labels">
                    {t.labels.length ? (
                      t.labels.map((l) => (
                        <span key={l} className="di-prop">
                          <i className="di-ldot" aria-hidden="true" />
                          {l}
                        </span>
                      ))
                    ) : (
                      <span className="di-dpr-n">None</span>
                    )}
                  </Row>
                )}
                <Row label="KPI">
                  <KpiRow task={t} onEdit={() => setSheet('kpi')} />
                </Row>
              </div>
            </Section>

            {live ? (
              <p className="di-note">
                The task’s description, files and comments are in Brain. {insidePath(live.url) ? <InsideLink link={live.url}>Open it in Brain</InsideLink> : null}
              </p>
            ) : (
              <>
                <Section title="Description">{t.description ? <div className="di-dp-box">{t.description}</div> : <div className="di-dp-none">No description.</div>}</Section>

                <Section title="Subtasks" count={`${done} / ${t.subtasks.length}`}>
                  {t.subtasks.length ? (
                    <>
                      <div className="di-progress" role="progressbar" aria-label="Subtasks done" aria-valuemin={0} aria-valuemax={t.subtasks.length} aria-valuenow={done}>
                        <span style={{ width: `${Math.round((done / t.subtasks.length) * 100)}%` }} />
                      </div>
                      <ul className="di-dp-list">
                        {t.subtasks.map((s) => (
                          <li key={s.key} className={`di-dp-li${s.done ? ' done' : ''}`}>
                            <Tag tone={s.done ? 'green' : 'gray'}>{s.done ? 'Done' : 'To do'}</Tag>
                            <span className="di-small di-muted">{s.key}</span>
                            <span className="di-grow">{s.title}</span>
                            <Avatar id={s.who} person={personOf(s.who)} />
                            <span className="di-sr">{nameOf(s.who)}</span>
                          </li>
                        ))}
                      </ul>
                    </>
                  ) : (
                    <div className="di-dp-none">No subtasks</div>
                  )}
                </Section>

                <Section title="Linked tasks" count={t.links.length || undefined}>
                  {t.links.length ? (
                    <ul className="di-dp-list">
                      {t.links.map((l) => (
                        <li key={l.ref} className="di-dp-li">
                          <Link2 size={14} aria-hidden="true" />
                          <b>{l.rel}</b>
                          {l.title ? <Link to={dataPaths.evidenceTask(l.ref)}>{`${l.ref} · ${l.title}`}</Link> : <span>{l.ref}</span>}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <div className="di-dp-none">No linked tasks</div>
                  )}
                </Section>

              </>
            )}

            <Section title="Evidence gate">
              {desc.error ? <LoadError error={desc.error} /> : <GateSection task={t} description={desc.data ?? null} kase={kase.data} onEditGate={() => setSheet('gate')} onEditDescription={() => setSheet('desc')} />}
            </Section>

            {live ? null : (
              <Section title="Attachments" count={t.files.length || undefined}>
                {t.files.length ? (
                  <ul className="di-dp-list">
                    {t.files.map((f) => (
                      <li key={f.name} className="di-dp-li">
                        <span className="di-fi" aria-hidden="true">
                          {f.name.split('.').pop()?.toUpperCase()}
                        </span>
                        <span className="di-grow">
                          <b>{f.name}</b>
                          <span className="di-dpr-n" style={{ display: 'block' }}>
                            {f.size} · {dayLabel(f.at)}
                          </span>
                        </span>
                        <span className="di-note">Opens in Brain</span>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <div className="di-dp-drop">
                    <Paperclip size={16} aria-hidden="true" />
                    <b>No attachments</b>
                    <span>Nothing is attached to this task</span>
                  </div>
                )}
              </Section>
            )}
          </div>
          <ActivityPane task={t} />
        </div>
      </main>
      {t.may.edit ? (
        <>
          {sheet === 'kpi' ? <KpiTagSheet open onOpenChange={(o) => setSheet(o ? 'kpi' : null)} task={t} /> : null}
          {sheet === 'gate' ? <GateSheet open onOpenChange={(o) => setSheet(o ? 'gate' : null)} task={t} description={desc.data ?? null} /> : null}
        </>
      ) : null}
      {sheet === 'desc' && (live ? live.may.describe : t.may.edit) ? <DescriptionSheet open onOpenChange={(o) => setSheet(o ? 'desc' : null)} task={t} description={desc.data ?? null} /> : null}
    </>
  );
}
