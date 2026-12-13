import type { ReactNode } from "react";

export function VedetteMark({ className = "h-5 w-5" }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <circle cx="6" cy="6" r="2.6" fill="#2563FF" />
      <circle cx="14" cy="6" r="2.6" fill="#2563FF" />
      <circle cx="6" cy="14" r="2.6" fill="#2563FF" />
      <circle cx="14" cy="14" r="2.6" fill="#1338D6" />
    </svg>
  );
}

export function Wordmark({
  onClick,
  inverted = false,
}: {
  onClick?: () => void;
  inverted?: boolean;
}) {
  const inner = (
    <span className="inline-flex items-center gap-2">
      <VedetteMark className="h-5 w-5" />
      <span
        className={`text-[20px] font-semibold tracking-tight transition-colors duration-300 ${
          inverted ? "text-white" : "text-[#0A0E1F]"
        }`}
      >
        vedette
      </span>
    </span>
  );

  if (!onClick) return inner;
  return (
    <button
      type="button"
      onClick={onClick}
      className="cursor-pointer rounded-md text-left transition-opacity hover:opacity-80 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#2563FF]"
    >
      {inner}
    </button>
  );
}

export type PillTone = "emerald" | "violet" | "amber" | "rose" | "cobalt" | "neutral";

const DOT_COLORS: Record<PillTone, string> = {
  emerald: "bg-[#12D14B]",
  violet: "bg-[#A86BFF]",
  amber: "bg-[#F3F76F]",
  rose: "bg-[#FB7185]",
  cobalt: "bg-[#2563FF]",
  neutral: "bg-slate-400",
};

const TEXT_COLORS_DARK: Record<PillTone, string> = {
  emerald: "text-[#4ADE80]",
  violet: "text-[#C4B5FD]",
  amber: "text-[#F3F76F]",
  rose: "text-[#FDA4AF]",
  cobalt: "text-[#93C5FD]",
  neutral: "text-slate-200",
};

const TEXT_COLORS_LIGHT: Record<PillTone, string> = {
  emerald: "text-[#047857]",
  violet: "text-[#5B21B6]",
  amber: "text-[#92400E]",
  rose: "text-[#BE123C]",
  cobalt: "text-[#1D4ED8]",
  neutral: "text-slate-700",
};

export function StatusPill({
  tone,
  children,
  dot = true,
  pulse = false,
  surface = "dark",
  microTag = false,
}: {
  tone: PillTone;
  children: ReactNode;
  dot?: boolean;
  pulse?: boolean;
  surface?: "dark" | "light";
  microTag?: boolean;
}) {
  const textClass =
    surface === "light" ? TEXT_COLORS_LIGHT[tone] : TEXT_COLORS_DARK[tone];

  return (
    <span
      className={`inline-flex items-center gap-1.5 text-xs font-medium leading-4 ${textClass} ${
        microTag
          ? surface === "light"
            ? "rounded-md bg-slate-100 px-2 py-0.5"
            : "rounded-md bg-[#1A244A] px-2 py-0.5"
          : ""
      }`}
    >
      {dot ? (
        <span
          className={`h-1.5 w-1.5 shrink-0 rounded-full ${DOT_COLORS[tone]} ${pulse ? "animate-pulse" : ""}`}
        />
      ) : null}
      {children}
    </span>
  );
}

export function Footer() {
  return (
    <div className="mx-auto flex w-full max-w-6xl items-center justify-end px-6 pt-2 pb-5 md:px-10">
      <span className="font-sans text-xs font-medium text-slate-400">
        a cosmognaut production
      </span>
    </div>
  );
}
