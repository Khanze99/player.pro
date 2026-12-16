export function BirthdayBadge({ label = "День рождения" }: { label?: string }) {
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      style={{ display: "inline-flex", width: 24, height: 24, flexShrink: 0, alignItems: "center", justifyContent: "center", borderRadius: 8, color: "var(--accent)", background: "color-mix(in srgb, var(--accent) 10%, transparent)", border: "1px solid color-mix(in srgb, var(--accent) 25%, transparent)" }}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="3" y="11" width="18" height="10" rx="2" />
        <path d="M3 15c2 2 4 2 6 0 2 2 4 2 6 0 2 2 4 2 6 0M8 8v3M16 8v3M8 3v2M16 3v2" />
      </svg>
    </span>
  );
}
