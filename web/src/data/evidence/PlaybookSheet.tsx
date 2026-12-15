import { useState } from 'react';
import { hasFigure } from '../../features/data/access';
import type { Playbook, Source } from '../../features/data/types';
import { Button } from '../common/Button';
import { TextArea, TextField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { SourcesField } from './SourcesField';

/** Mounted when it opens. Create or edit an evidence playbook. Tasks that already use it keep their own copy. */
export function PlaybookSheet({ open, onOpenChange, playbook }: { open: boolean; onOpenChange: (open: boolean) => void; playbook: Playbook | null }) {
  const { evidence } = useRepos();
  const toast = useToast();
  const [name, setName] = useState(playbook?.name ?? '');
  const [what, setWhat] = useState(playbook?.what ?? '');
  const [where, setWhere] = useState<Source[]>(() => playbook?.where ?? []);
  const [errors, setErrors] = useState<{ name?: string; what?: string; where?: string }>({});
  const [busy, setBusy] = useState(false);


  const save = async () => {
    const errs = {
      ...(name.trim() ? {} : { name: 'Name the kind of task.' }),
      ...(!what.trim() ? { what: 'Say what to look for.' } : hasFigure(what) ? { what: 'Name the fact in words, never a figure.' } : {}),
      ...(where.length ? {} : { where: 'Choose at least one place to look.' }),
    };
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      if (playbook) await evidence.updatePlaybook(playbook.id, { name: name.trim(), what: what.trim(), where }, playbook.version);
      else await evidence.createPlaybook({ name: name.trim(), what: what.trim(), where });
      toast.show(playbook ? `Playbook “${name.trim()}” saved` : `Playbook “${name.trim()}” created`);
      onOpenChange(false);
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={playbook ? 'Edit playbook' : 'New playbook'}
      description={`Tasks that already use this playbook keep their own copy${playbook ? '; your change applies to new tasks' : ''}.`}
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => void save()} disabled={busy}>
            {playbook ? 'Save changes' : 'Create playbook'}
          </Button>
        </>
      }
    >
      <TextField label="Kind of task" value={name} error={errors.name} placeholder="For example: Sign a contract" onChange={(e) => setName(e.target.value)} />
      <TextArea label="What to look for" value={what} error={errors.what} hint="The fact that proves it done, in names and directions, never a figure." onChange={(e) => setWhat(e.target.value)} />
      <SourcesField value={where} onChange={setWhere} error={errors.where} />
    </Sheet>
  );
}
