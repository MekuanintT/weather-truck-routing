interface Props {
  onOpenRules: () => void;
}

export function Navbar({ onOpenRules }: Props) {
  return (
    <header className="nav">
      <div className="nav-brand">
        <svg width="28" height="28" viewBox="0 0 28 28" aria-hidden="true">
          <rect width="28" height="28" rx="7" fill="currentColor" />
          <path d="M7 20c4-1 3-7 7-7s3-5 7-5" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />
          <circle cx="7" cy="20" r="2" fill="#fff" />
          <circle cx="21" cy="8" r="2" fill="#fff" />
        </svg>
        <div>
          <div className="nav-title">Weather-aware truck routing</div>
          <div className="nav-sub">Route risk from the forecast at your arrival time</div>
        </div>
      </div>
      <button type="button" className="nav-link" onClick={onOpenRules}>
        <span className="nav-long">How risk is scored</span>
        <span className="nav-short">Risk rules</span>
      </button>
    </header>
  );
}
