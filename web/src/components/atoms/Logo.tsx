import { useId } from "react";
import {
  SYMBOL_STEM,
  SYMBOL_STEM_WIDTH,
  SYMBOL_STRANDS,
  SYMBOL_STRAND_WIDTH,
  SYMBOL_TONES,
  SYMBOL_VIEWBOX,
  type SymbolTone,
} from "../../shared/brand";

interface LogoProps {
  tone?: SymbolTone;
  /** Hide the name and keep only the symbol (for example, in a collapsed sidebar). */
  symbolOnly?: boolean;
  className?: string;
}

/** The Pricor symbol and name, the same geometry the landing uses (see shared/brand.ts). */
export function Logo({ tone = "light", symbolOnly = false, className }: LogoProps) {
  const gradient = `brand-${useId().replace(/:/g, "")}`;
  const colors = SYMBOL_TONES[tone];
  return (
    <span className={["brand", className].filter(Boolean).join(" ")}>
      <svg className="brand__symbol" viewBox={SYMBOL_VIEWBOX} aria-hidden="true" focusable="false">
        <defs>
          <linearGradient id={gradient} gradientUnits="userSpaceOnUse" x1="0" y1="2" x2="0" y2="20">
            <stop offset="0" stopColor={colors.from} />
            <stop offset="0.55" stopColor={colors.from} />
            <stop offset="1" stopColor={colors.to} />
          </linearGradient>
        </defs>
        <g fill="none" strokeLinecap="round">
          {SYMBOL_STRANDS.map((d) => (
            <path key={d} d={d} stroke={`url(#${gradient})`} strokeWidth={SYMBOL_STRAND_WIDTH} />
          ))}
          <path d={SYMBOL_STEM} stroke={colors.stem} strokeWidth={SYMBOL_STEM_WIDTH} />
        </g>
      </svg>
      <span className={symbolOnly ? "sr-only" : "brand__name"}>Pricor</span>
    </span>
  );
}
