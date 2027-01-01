import React from "react";

interface MarkProps {
  className?: string;
}

export function AuthentinMark({ className = "h-8 w-8" }: MarkProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden="true"
    >
      {/* Primary cobalt-blue folded ribbon A */}
      <path
        d="M32 6L10 56H21.5L32 30.5L42.5 56H54L32 6Z"
        fill="#2563EB"
      />
      {/* Geometric bottom-left ribbon fold */}
      <path
        d="M10 56L21.5 56L27.2 42.2L17.4 39.2L10 56Z"
        fill="#1D4ED8"
      />
      {/* Crossbar */}
      <path
        d="M23.5 39H39.5L37 45.5H21L23.5 39Z"
        fill="#2563EB"
      />
      {/* Fountain-pen nib slit + breather hole at apex */}
      <rect x="30.8" y="10" width="2.4" height="12.5" rx="1.2" fill="#FFFFFF" />
      <circle cx="32" cy="24.2" r="2.6" fill="#FFFFFF" />
      {/* White negative-space separation behind emerald checkmark */}
      <path
        d="M31 44.5L39.5 53L57 32.5"
        stroke="#FFFFFF"
        strokeWidth="8.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Bold emerald-green checkmark */}
      <path
        d="M31 44.5L39.5 53L57 32.5"
        stroke="#10B981"
        strokeWidth="4.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function AuthentinLoadingMark({ className = "h-16 w-16" }: MarkProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`authentin-breathe will-change-transform ${className}`}
      aria-label="Authentin verifying"
    >
      {/* Primary cobalt-blue folded ribbon A */}
      <path
        d="M32 6L10 56H21.5L32 30.5L42.5 56H54L32 6Z"
        fill="#2563EB"
      />
      {/* Geometric bottom-left ribbon fold */}
      <path
        d="M10 56L21.5 56L27.2 42.2L17.4 39.2L10 56Z"
        fill="#1D4ED8"
      />
      {/* Crossbar */}
      <path
        d="M23.5 39H39.5L37 45.5H21L23.5 39Z"
        fill="#2563EB"
      />
      {/* Fountain-pen nib slit + breather hole at apex */}
      <rect x="30.8" y="10" width="2.4" height="12.5" rx="1.2" fill="#FFFFFF" />
      <circle cx="32" cy="24.2" r="2.6" fill="#FFFFFF" />
      {/* White negative-space separation behind emerald checkmark */}
      <path
        d="M31 44.5L39.5 53L57 32.5"
        stroke="#FFFFFF"
        strokeWidth="8.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* Bold emerald-green checkmark with subtle opacity pulse */}
      <path
        d="M31 44.5L39.5 53L57 32.5"
        stroke="#10B981"
        strokeWidth="4.8"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="authentin-check-pulse"
      />
    </svg>
  );
}

interface WordmarkProps {
  className?: string;
}

export function AuthentinWordmark({ className = "text-xl" }: WordmarkProps) {
  return (
    <span
      className={`inline-flex items-baseline font-serif font-semibold tracking-[-0.02em] text-[#0F172A] ${className}`}
    >
      <span>Authent</span>
      <span className="relative inline-block">
        <span>{"\u0131"}</span>
        <span
          className="absolute left-1/2 top-[0.14em] h-[0.16em] w-[0.16em] -translate-x-1/2 rounded-full bg-[#10B981]"
          aria-hidden="true"
        />
      </span>
      <span>n</span>
    </span>
  );
}

interface BrandProps {
  subtitle?: string;
  markClassName?: string;
  wordmarkClassName?: string;
}

export function AuthentinBrand({
  subtitle,
  markClassName = "h-7 w-7",
  wordmarkClassName = "text-lg leading-tight",
}: BrandProps) {
  return (
    <div className="flex min-w-0 items-center gap-2.5">
      <AuthentinMark className={`shrink-0 ${markClassName}`} />
      <div className="min-w-0">
        <AuthentinWordmark className={wordmarkClassName} />
        {subtitle && (
          <p className="truncate text-[11px] text-[#475569]">{subtitle}</p>
        )}
      </div>
    </div>
  );
}
