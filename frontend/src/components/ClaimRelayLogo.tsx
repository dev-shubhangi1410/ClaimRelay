import "../logo.css";

interface ClaimRelayLogoProps {
  variant?: "inline" | "stacked" | "mark";
}

export function ClaimRelayLogo({ variant = "inline" }: ClaimRelayLogoProps) {
  return <span className={`claimrelay-logo claimrelay-logo-${variant}`} role="img" aria-label="ClaimRelay">
    <svg className="claimrelay-logo-symbol" viewBox="0 0 90 78" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="claimrelay-mark-gradient" x1="0" y1="1" x2="1" y2="0">
          <stop offset="0" stopColor="#24ad8b" />
          <stop offset="1" stopColor="#37c7a2" />
        </linearGradient>
      </defs>
      <path d="M59 16 C47 8 31 9 20 20 C8 32 9 49 21 60 C32 71 48 70 60 61" fill="none" stroke="url(#claimrelay-mark-gradient)" strokeWidth="10" strokeLinecap="round" />
      <path d="M67 34 V44 M74 28 V50 M81 34 V44" fill="none" stroke="#1aa684" strokeWidth="4" strokeLinecap="round" />
    </svg>
    {variant !== "mark" && <span className="claimrelay-wordmark">Claim<span>Relay</span></span>}
  </span>;
}
