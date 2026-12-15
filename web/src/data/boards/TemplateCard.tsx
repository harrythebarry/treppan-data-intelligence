import { Lock } from 'lucide-react';
import type { Template, Widget } from '../../features/data/types';
import { Button } from '../common/Button';
import { Tag } from '../common/Tag';
import { usePersona } from '../persona/usePersona';
import { plural, type TemplateFacts } from './boardRules';

/** A template: the question it answers, its owner, whether every tile is certified, and its tiles (locked ones marked). */
export function TemplateCard({ template: t, facts, library, busy, onUse, onDelete }: { template: Template; facts: TemplateFacts; library: Widget[]; busy: boolean; onUse: () => void; onDelete?: () => void }) {
  const { sees } = usePersona();
  return (
    <article className="di-card pad di-tpl" aria-labelledby={`tpl-${t.id}`}>
      <div className="di-row center between tight">
        <h2 id={`tpl-${t.id}`} className="di-grow">
          {t.title}
        </h2>
        {t.madeBy ? <Tag tone="blue">{t.shared ? 'For everybody' : 'Yours'}</Tag> : null}
        {facts.certified ? <Tag tone="green">Certified tiles</Tag> : <Tag tone="amber">Some tiles not certified</Tag>}
      </div>
      <p className="di-small di-muted">{t.question}</p>
      <span className="di-small di-muted">
        {plural(facts.tiles, 'tile')} · owner {facts.owner}
        {facts.locked ? ` · ${facts.locked} locked for you` : ''}
      </span>
      <ul className="di-tpl-tiles" aria-label={`Tiles in ${t.title}`}>
        {t.widgets.map((id) => {
          const w = library.find((x) => x.id === id);
          const open = !!w && sees({ id: w.kpi, domain: w.domain }, w.request.groupBy ? 'Group' : (w.request.slice ?? 'Group'));
          return (
            <li key={id}>
              {open ? null : <Lock size={11} aria-label="Locked for you" />}
              {w?.title ?? id}
            </li>
          );
        })}
      </ul>
      <Button size="sm" variant="primary" disabled={busy} onClick={onUse} aria-label={`Use the template ${t.title}`} className="di-tpl-use">
        {busy ? 'Creating…' : 'Use template'}
      </Button>
      {onDelete ? (
        <Button size="sm" onClick={onDelete} aria-label={`Delete the template ${t.title}`}>
          Delete
        </Button>
      ) : null}
    </article>
  );
}
