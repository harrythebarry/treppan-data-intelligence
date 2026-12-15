import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Template, Widget } from '../../features/data/types';
import { Card } from '../common/Card';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { useToast } from '../common/toast';
import { useSoftDelete } from '../common/useSoftDelete';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { templateFacts } from './boardRules';
import { TemplateCard } from './TemplateCard';
import { FOCUS_TITLE, useKpis, useLibrary, useLoad, useTemplates } from './useBoards';
import { useExtended } from './useExtended';

/** `/data/boards/templates`: the template gallery. Using one makes a board the person owns, in My boards. */
export function TemplatesPage() {
  usePageTitle('Templates');
  const { boards } = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const templates = useTemplates();
  const library = useLibrary();
  const kpis = useKpis();
  const load = useLoad();
  const { sees, me } = usePersona();
  const x = useExtended();
  const softDelete = useSoftDelete();
  const [busy, setBusy] = useState<string | null>(null);
  const seen = (w: Widget) => sees({ id: w.kpi, domain: w.domain }, w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));

  const use = async (t: Template) => {
    setBusy(t.id);
    try {
      const b = await boards.createFromTemplate(t.id);
      toast.show(`Board “${b.title}” created from the template`);
      navigate(dataPaths.board(b.id), { state: FOCUS_TITLE });
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(null);
    }
  };

  const remove = (t: Template) =>
    void softDelete({
      confirm: { title: `Delete the template “${t.title}”?`, body: 'Boards already made from it stay. You can undo this now.', confirmLabel: 'Delete template' },
      remove: async () => {
        const gone = await x!.removeTemplate(t.id, t.version ?? 1);
        await templates.reload();
        return gone;
      },
      restore: () => x!.restoreTemplate(t.id).then(() => templates.reload()),
      done: `Template “${t.title}” deleted`,
    });

  /* A template may hold figures of one business, which the library does not list. */
  const tilesOf = (t: Template) => (t.own?.length ? [...(library.data ?? []), ...t.own] : (library.data ?? []));
  const failed = templates.error ?? library.error;
  return (
    <main className="di-main" id="di-main">
      <div className="di-page">
        <div className="di-row center between">
          <div className="di-stack" style={{ gap: 4 }}>
            <h1>Templates</h1>
            <p className="di-muted">Start a board from a template, then shape it with a sentence. Tiles you cannot see stay locked for you, and open for colleagues with access.</p>
          </div>
          {load ? <Stale load={load} /> : null}
        </div>
        {failed && (!templates.data || !library.data) ? (
          <Card pad>
            <DataUnavailable
              onRetry={() => {
                void templates.reload();
                void library.reload();
              }}
            />
          </Card>
        ) : !templates.data || !library.data ? (
          <div className="di-grid di-g-cards" aria-busy="true" aria-label="Loading templates">
            {[0, 1, 2, 3].map((i) => (
              <div key={i} className="di-skel" style={{ height: 150 }} />
            ))}
          </div>
        ) : !templates.data.length ? (
          <Card>
            <EmptyState title="No templates yet">Your finance owners publish templates here.</EmptyState>
          </Card>
        ) : (
          <div className="di-grid di-g-cards">
            {templates.data.map((t) => (
              <TemplateCard key={t.id} template={t} facts={templateFacts(t, tilesOf(t), kpis.data ?? [], seen)} library={tilesOf(t)} busy={busy === t.id} onUse={() => void use(t)} onDelete={x && t.madeBy && t.madeBy === me?.id ? () => remove(t) : undefined} />
            ))}
          </div>
        )}
      </div>
    </main>
  );
}
