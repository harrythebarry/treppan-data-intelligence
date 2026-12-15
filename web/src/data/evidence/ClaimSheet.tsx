import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from '../common/Button';
import { SelectField, TextArea } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';
import { useRepos } from '../context';
import { dataPaths } from '../paths';
import { usePersona } from '../persona/usePersona';
import { useDataResource } from '../useData';
import { VERDICT } from './labels';

const WHERE = ['Typed in', 'A meeting', 'A Dataroom message', 'A report or board pack'];

/**
 * Check a claim: a statement tested against the certified figures and the records the person may open. It opens a case
 * with its verdict (computed by code) and goes to it. Only figures the person's access covers are offered.
 */
export function ClaimSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const repos = useRepos();
  const toast = useToast();
  const navigate = useNavigate();
  const { sees } = usePersona();
  const kpis = useDataResource('kpis', () => repos.figures.kpis());
  const choices = (kpis.data ?? []).filter((k) => k.cert !== 'work' && sees(k, 'Group'));
  const [text, setText] = useState('');
  const [where, setWhere] = useState(WHERE[0]);
  const [kpi, setKpi] = useState('');
  const [errors, setErrors] = useState<{ text?: string; kpi?: string }>({});
  const [busy, setBusy] = useState(false);
  /* No figure is chosen for the person: a claim checked against the wrong figure gives a wrong verdict. */
  const chosen = choices.some((k) => k.id === kpi) ? kpi : '';

  const check = async () => {
    const errs = { ...(text.trim() ? {} : { text: 'Write the statement to check.' }), ...(chosen ? {} : { kpi: 'Choose the figure it is about.' }) };
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    try {
      const c = await repos.evidence.claim({ text: text.trim(), where, kpi: chosen });
      toast.show(c.state === 'checking' ? 'The statement is being checked: its case shows the verdict when it is in' : `Claim checked: ${VERDICT[c.verdict].label}`);
      onOpenChange(false);
      setText('');
      navigate(dataPaths.evidenceCase(c.id));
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
      title="Check a claim"
      description="Evidence Intelligence tests a statement against the certified figures and the records you may open, and opens a case with its verdict."
      footer={
        <>
          <Button onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button variant="primary" onClick={() => void check()} disabled={busy}>
            Check it
          </Button>
        </>
      }
    >
      <TextArea label="The statement" rows={3} value={text} error={errors.text} placeholder="For example: we collected 92% in October" onChange={(e) => setText(e.target.value)} />
      <SelectField label="Where it was said" value={where} onChange={(e) => setWhere(e.target.value)} options={WHERE.map((w) => ({ value: w, label: w }))} />
      <SelectField
        label="About which figure"
        value={chosen}
        error={errors.kpi}
        onChange={(e) => {
          setKpi(e.target.value);
          setErrors((x) => ({ ...x, kpi: undefined }));
        }}
        options={choices.length ? [{ value: '', label: 'Choose the figure it is about' }, ...choices.map((k) => ({ value: k.id, label: k.label }))] : [{ value: '', label: kpis.data ? 'No figure your access covers' : 'Loading figures…' }]}
        hint="Only figures your access covers are offered."
      />
    </Sheet>
  );
}
