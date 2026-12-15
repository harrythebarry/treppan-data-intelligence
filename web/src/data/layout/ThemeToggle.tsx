import { Moon, Sun } from 'lucide-react';
import type { DataTheme } from './prefs';

/** Light and dark, as Brain's top bar has them. Remembered per browser (`di-theme`). */
export function ThemeToggle({ theme, onChange }: { theme: DataTheme; onChange: (t: DataTheme) => void }) {
  return (
    <div className="di-seg" role="group" aria-label="Theme">
      <button type="button" className={theme === 'light' ? 'on' : ''} aria-pressed={theme === 'light'} aria-label="Light theme" title="Light" onClick={() => onChange('light')}>
        <Sun size={15} aria-hidden="true" />
      </button>
      <button type="button" className={theme === 'dark' ? 'on' : ''} aria-pressed={theme === 'dark'} aria-label="Dark theme" title="Dark" onClick={() => onChange('dark')}>
        <Moon size={15} aria-hidden="true" />
      </button>
    </div>
  );
}
