import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router-dom';
import { describeError, isDataError } from '../../features/data/errors';
import { revalidateAll } from '../../features/data/useResource';
import { usePortalRoot } from '../context';
import { TOAST_MS, ToastContext, UNDO_MS, type ToastApi, type ToastOptions } from './toast';

type Item = ToastOptions & { id: number; text: string };

/** Toasts at the bottom of the app, in a polite live region. An Undo toast lasts 10 seconds. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const root = usePortalRoot();
  const [items, setItems] = useState<Item[]>([]);
  const seq = useRef(0);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const dismiss = useCallback((id: number) => {
    setItems((xs) => xs.filter((x) => x.id !== id));
    const t = timers.current.get(id);
    if (t) clearTimeout(t);
    timers.current.delete(id);
  }, []);

  const show = useCallback(
    (text: string, opts: ToastOptions = {}) => {
      const id = ++seq.current;
      setItems((xs) => [...xs.slice(-2), { id, text, ...opts }]);
      timers.current.set(id, setTimeout(() => dismiss(id), opts.undo ? UNDO_MS : TOAST_MS));
    },
    [dismiss],
  );
  const api = useMemo<ToastApi>(() => ({ show, error: (e) => show(describeError(e), { tone: 'error', ...(isDataError(e, 'version_conflict') ? { action: { label: 'Reload', run: () => revalidateAll() } } : {}) }) }), [show]);

  useEffect(() => {
    const all = timers.current;
    return () => all.forEach((t) => clearTimeout(t));
  }, []);

  const region = (
    <div className="di-toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`di-toast${t.tone === 'error' ? ' err' : ''}`}>
          <span>{t.text}</span>
          {t.link ? (
            <>
              <span aria-hidden="true">·</span>
              <Link to={t.link.to} onClick={() => dismiss(t.id)}>
                {t.link.label}
              </Link>
            </>
          ) : null}
          {t.action ? (
            <button
              type="button"
              className="di-tbtn"
              onClick={() => {
                dismiss(t.id);
                void Promise.resolve(t.action?.run());
              }}
            >
              {t.action.label}
            </button>
          ) : null}
          {t.undo ? (
            <button
              type="button"
              className="di-tbtn"
              onClick={async () => {
                dismiss(t.id);
                try {
                  await t.undo?.();
                } catch (e) {
                  api.error(e);
                }
              }}
            >
              Undo
            </button>
          ) : null}
        </div>
      ))}
    </div>
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      {root ? createPortal(region, root) : region}
    </ToastContext.Provider>
  );
}
