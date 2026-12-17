export default function BrandLogo({ compact = false, size = 34 }) {
  return (
    <span className="brand-lockup">
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        aria-hidden="true"
        className="brand-svg"
      >
        <defs>
          <linearGradient id="aplioraMark" x1="8" y1="8" x2="56" y2="56" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#7C3AED" />
            <stop offset="55%" stopColor="#3B82F6" />
            <stop offset="100%" stopColor="#22D3EE" />
          </linearGradient>
        </defs>
        <rect x="3" y="3" width="58" height="58" rx="16" fill="#0B1120" />
        <rect x="4" y="4" width="56" height="56" rx="15" stroke="url(#aplioraMark)" strokeOpacity="0.45" strokeWidth="2" />
        <path d="M32 14L49 48H40.5L32 30.5L23.5 48H15L32 14Z" fill="url(#aplioraMark)" />
        <path d="M23 39.5H41" stroke="#22D3EE" strokeWidth="2.8" strokeLinecap="round" />
        <circle cx="48" cy="18" r="3" fill="#22D3EE" />
      </svg>
      {!compact && (
        <span className="brand-words">
          <strong>Apliora AI</strong>
          <small>Intelligently in Motion</small>
        </span>
      )}
    </span>
  );
}
