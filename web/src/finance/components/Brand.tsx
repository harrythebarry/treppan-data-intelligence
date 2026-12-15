/** The product mark: four ledger bars. */
export function BrandMark() {
  return (
    <span className="brand-mark" aria-hidden="true">
      <svg viewBox="0 0 32 32" fill="none">
        <rect width="32" height="32" rx="8" fill="var(--primary)" />
        <path d="M9 22v-6M14 22V11M19 22v-4M24 22V9" stroke="white" strokeWidth="3" strokeLinecap="round" />
      </svg>
    </span>
  );
}
