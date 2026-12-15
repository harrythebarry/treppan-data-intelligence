import { FileDown } from 'lucide-react';
import { useState } from 'react';
import { liveEvidence, type EvidenceLive, type PackAbout } from '../../features/data/http/evidence';
import { authorizedFetch } from '../../shared/api/client';
import { Button } from '../common/Button';
import { useToast } from '../common/toast';
import { useRepos } from '../context';

/** The file, with the person's own sign-in: never a plain link, which would carry none. */
async function download(path: string): Promise<void> {
  const r = await authorizedFetch(path, {});
  if (!r.ok) throw new Error('The pack could not be fetched. Make it again.');
  const name = /filename="?([^";]+)"?/.exec(r.headers.get('Content-Disposition') ?? '')?.[1] ?? 'evidence-pack.pdf';
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** An evidence pack as a PDF, made in the background and cut to the person's export access. Only on the data engine. */
export function PackButton({ about }: { about: PackAbout }) {
  const live = liveEvidence(useRepos().evidence);
  return live ? <Pack live={live} about={about} /> : null;
}

function Pack({ live, about }: { live: EvidenceLive; about: PackAbout }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const go = async () => {
    setBusy(true);
    try {
      await download(live.packPath(await live.pack(about)));
      toast.show('Evidence pack made. What you may not export reads “Outside your export access” in it');
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button size="sm" disabled={busy} onClick={() => void go()} icon={<FileDown size={13} aria-hidden="true" />}>
      {busy ? 'Making the pack…' : 'Evidence pack (PDF)'}
    </Button>
  );
}
