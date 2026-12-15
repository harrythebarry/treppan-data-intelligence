import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import type { Template, Widget } from '../../features/data/types';
import { Card } from '../common/Card';
import { DataUnavailable } from '../common/DataUnavailable';
import { EmptyState } from '../common/EmptyState';
import { Stale } from '../common/Stale';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { usePageTitle } from '../layout/pageTitle';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { templateFacts } from './boardRules';
import { TemplateCard } from './TemplateCard';
import { FOCUS_TITLE, useKpis, useLibrary, useLoad, useTemplates } from './useBoards';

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
  const { sees } = usePersona();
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
              <TemplateCard key={t.id} template={t} facts={templateFacts(t, library.data ?? [], kpis.data ?? [], seen)} library={library.data ?? []} busy={busy === t.id} onUse={() => void use(t)} />
            ))}
          </div>
        )}
      </div>
    </main>
  );
}
