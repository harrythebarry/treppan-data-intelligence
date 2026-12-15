import { useState } from 'react';
import { describeError } from '../../features/data/errors';
import type { BoardsExtended } from '../../features/data/http/boards';
import type { Board, Filters, Page } from '../../features/data/types';
import { authorizedFetch } from '../../shared/api/client';
import { Button } from '../common/Button';
import { SelectField } from '../common/Field';
import { Sheet } from '../common/Sheet';
import { useToast } from '../common/toast';

/** The file, with the person's own sign-in: never a plain link, which would carry none. */
async function fetchFile(path: string): Promise<{ blob: Blob; name: string }> {
  const r = await authorizedFetch(path, {});
  if (!r.ok) throw new Error('The file could not be fetched. Export it again.');
  const name = /filename="?([^";]+)"?/.exec(r.headers.get('Content-Disposition') ?? '')?.[1] ?? 'board';
  return { blob: await r.blob(), name };
}

function save(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** This page as a PDF or an Excel file. Made in the background, cut to export access, with the person's name on it. */
export function ExportSheet({ board: b, page, filters, x, onClose }: { board: Board; page: Page; filters: Filters; x: BoardsExtended; onClose: () => void }) {
  const toast = useToast();
  const [format, setFormat] = useState<'pdf' | 'xlsx'>('pdf');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      const { blob, name } = await fetchFile(x.filePath(await x.exportPage(b.id, page.id, format, filters)));
      save(blob, name);
      toast.show(`Exported “${page.name}”, marked with your name and the date`);
      onClose();
    } catch (e) {
      setError(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title="Export this page"
      footer={
        <>
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="primary" disabled={busy} onClick={() => void go()}>
            {busy ? 'Making the file…' : 'Export'}
          </Button>
        </>
      }
    >
      <p className="di-muted">“{page.name}”, with the filters now on the page. Your name and the date are written on the file.</p>
      <SelectField
        label="File"
        value={format}
        options={[
          { value: 'pdf', label: 'PDF' },
          { value: 'xlsx', label: 'Excel' },
        ]}
        onChange={(e) => setFormat(e.target.value as 'pdf' | 'xlsx')}
      />
      {error ? (
        <p className="di-alert" role="alert">
          {error}
        </p>
      ) : null}
      <span className="di-note" role="status">
        {busy ? 'This takes a few seconds. Keep this panel open.' : 'A figure you may see but not export reads “Outside your export access” in the file, and the file names the companies it covers.'}
      </span>
    </Sheet>
  );
}
