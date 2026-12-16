interface ChevronIconProps {
  opened: boolean;
  /** SVG width/height in px (default 16). */
  size?: number;
}

/** Collapse toggle chevron — rotates when `opened`. */
export function ChevronIcon({ opened, size = 16 }: ChevronIconProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={{
        flexShrink: 0,
        opacity: 0.7,
        transform: opened ? 'rotate(180deg)' : 'rotate(0deg)',
        transition: 'transform 150ms ease',
      }}
    >
      <path d="m6 9 6 6 6-6" />
    </svg>
  );
}
