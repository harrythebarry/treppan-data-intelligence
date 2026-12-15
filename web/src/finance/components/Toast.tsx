/* oxlint-disable react/only-export-components -- carried over from Decision-Intelligence (not Fast Refresh or lint-clean by design) */
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, X } from "lucide-react";

type Toast = { id: number; text: string; link?: { to: string; label: string } };
const Context = createContext<(text: string, link?: Toast["link"]) => void>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = (id: number) => setToasts((all) => all.filter((t) => t.id !== id));
  const show = useCallback((text: string, link?: Toast["link"]) => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all.slice(-2), { id, text, link }]);
    setTimeout(() => dismiss(id), 6000);
  }, []);
  return (
    <Context.Provider value={show}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div className="toast" key={t.id}>
            <CheckCircle2 size={16} />
            <span>{t.text}</span>
            {t.link && (
              <Link to={t.link.to} onClick={() => dismiss(t.id)}>
                {t.link.label}
              </Link>
            )}
            <button aria-label="Dismiss" onClick={() => dismiss(t.id)}>
              <X size={14} />
            </button>
          </div>
        ))}
      </div>
    </Context.Provider>
  );
}

export const useToast = () => useContext(Context);
