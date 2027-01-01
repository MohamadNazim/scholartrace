import React from "react";

interface MarkProps {
  className?: string;
  size?: number;
}

export function AuthentinMark({ className = "h-8 w-8", size }: MarkProps) {
  return (
    <svg
      viewBox="0 0 64 64"
      width={size}
      height={size}
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={`shrink-0 ${className}`}
      style={{ flexShrink: 0 }}
      aria-hidden="true"
    >
      {/* Left primary leg & structural fold: Deep Obsidian #0B1120 */}
      <path d="M32 6L10 56H21.5L32 30.5V6Z" fill="#0B1120" />
      <path d="M10 56L21.5 56L27.2 42.2L17.4 39.2L10 56Z" fill="#0B1120" />
      <path d="M23.5 39H32V45.5H21L23.5 39Z" fill="#0B1120" />
      {/* Right leg & inner bevel: Electric Cobalt #2563EB */}
      <path d="M32 6L54 56H42.5L32 30.5V6Z" fill="#2563EB" />
      <path d="M32 39H39.5L37 45.5H32V39Z" fill="#2563EB" />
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
      {/* Mint Emerald checkmark notch across right leg */}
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

interface WordmarkProps {
  className?: string;
}

export function AuthentinWordmark({ className = "text-xl" }: WordmarkProps) {
  return (
    <span
      className={`inline-flex items-baseline font-sans font-extrabold tracking-[-0.03em] ${className}`}
    >
      <span className="text-[#0B1120]">Authen</span>
      <span className="inline-flex items-baseline text-[#2563EB]">
        <span>t</span>
        <span className="relative inline-block">
          <span>{"\u0131"}</span>
          <span
            className="absolute left-1/2 top-[0.12em] h-[0.17em] w-[0.17em] -translate-x-1/2 rounded-full bg-[#10B981]"
            aria-hidden="true"
          />
        </span>
        <span>n</span>
      </span>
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
  markClassName = "h-8 w-8",
  wordmarkClassName = "text-[22px] leading-tight",
}: BrandProps) {
  return (
    <div className="flex min-w-0 shrink-0 items-center gap-2.5">
      <AuthentinMark className={markClassName} />
      <div className="min-w-0">
        <AuthentinWordmark className={wordmarkClassName} />
        {subtitle && (
          <p className="truncate text-[11px] font-semibold text-[#334155]">
            {subtitle}
          </p>
        )}
      </div>
    </div>
  );
}
