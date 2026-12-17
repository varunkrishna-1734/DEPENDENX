import type { HTMLAttributes, ReactNode } from "react";
import type { Confidence, ImpactKind, RiskLevel, Severity } from "../types";

/** A card that rain lands on. Every `Card` is registered with the rain engine via `data-rain-surface`. */
export function Card({ className = "", children, hover = false, ...rest }: HTMLAttributes<HTMLDivElement> & { hover?: boolean }) {
  return (
    <div data-rain-surface className={`glass ${hover ? "glass-hover" : ""} ${className}`} {...rest}>
      {children}
    </div>
  );
}

export const RISK_COLOR: Record<RiskLevel, string> = { HIGH: "#ff5d6c", MEDIUM: "#ffa94d", LOW: "#3ddc97" };

export function RiskBadge({ level, className = "" }: { level: RiskLevel; className?: string }) {
  const cls = {
    HIGH: "bg-risk-high/15 text-risk-high ring-1 ring-risk-high/40",
    MEDIUM: "bg-risk-med/15 text-risk-med ring-1 ring-risk-med/40",
    LOW: "bg-risk-low/15 text-risk-low ring-1 ring-risk-low/40",
  }[level];
  return <span className={`chip ${cls} ${className}`}>{level}</span>;
}

export function ImpactBadge({ impact }: { impact: ImpactKind }) {
  const map: Record<ImpactKind, string> = {
    SOURCE: "bg-violet-500/15 text-violet-300 ring-1 ring-violet-400/40",
    DIRECT: "bg-rain-500/15 text-rain-300 ring-1 ring-rain-400/40",
    INDIRECT: "bg-indigo-500/15 text-indigo-300 ring-1 ring-indigo-400/40",
    NONE: "bg-white/5 text-slate-400 ring-1 ring-white/10",
  };
  const label: Record<ImpactKind, string> = { SOURCE: "Changed", DIRECT: "Direct", INDIRECT: "Indirect", NONE: "No impact" };
  return <span className={`chip ${map[impact]}`}>{label[impact]}</span>;
}

export function ConfidenceBadge({ confidence }: { confidence: Confidence }) {
  const map: Record<Confidence, string> = {
    CONFIRMED: "bg-risk-high/15 text-risk-high ring-1 ring-risk-high/40",
    POSSIBLE: "bg-risk-med/15 text-risk-med ring-1 ring-risk-med/40",
    UNLIKELY: "bg-risk-low/15 text-risk-low ring-1 ring-risk-low/40",
    NONE: "bg-white/5 text-slate-400 ring-1 ring-white/10",
  };
  const label: Record<Confidence, string> = {
    CONFIRMED: "Confirmed break",
    POSSIBLE: "Possible break",
    UNLIKELY: "Unlikely",
    NONE: "—",
  };
  return <span className={`chip ${map[confidence]}`}>{label[confidence]}</span>;
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const map: Record<Severity, [string, string]> = {
    breaking: ["Breaking", "bg-risk-high/15 text-risk-high ring-1 ring-risk-high/40"],
    potentially_breaking: ["Potentially breaking", "bg-risk-med/15 text-risk-med ring-1 ring-risk-med/40"],
    non_breaking: ["Non-breaking", "bg-risk-low/15 text-risk-low ring-1 ring-risk-low/40"],
    internal: ["Internal", "bg-white/5 text-slate-400 ring-1 ring-white/10"],
  };
  const [text, cls] = map[severity];
  return <span className={`chip ${cls}`}>{text}</span>;
}

export function Spinner({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 py-16 text-slate-400">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-rain-400 border-t-transparent" />
      {label}
    </div>
  );
}

export function ErrorBox({ message, action }: { message: string; action?: ReactNode }) {
  return (
    <Card className="border-risk-high/40 p-6">
      <div className="label text-risk-high">Something went wrong</div>
      <p className="mt-2 text-slate-300">{message}</p>
      {action && <div className="mt-4">{action}</div>}
    </Card>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <Card className="p-10 text-center">
      <h3 className="font-display text-xl text-white">{title}</h3>
      <div className="mx-auto mt-2 max-w-md text-sm text-slate-400">{children}</div>
    </Card>
  );
}

export function PageHeader({ eyebrow, title, children }: { eyebrow: string; title: string; children?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4 animate-fadeup">
      <div>
        <div className="label text-rain-400">{eyebrow}</div>
        <h1 className="mt-1 font-display text-3xl font-bold text-white md:text-4xl">{title}</h1>
      </div>
      {children && <div className="flex flex-wrap items-center gap-3">{children}</div>}
    </div>
  );
}

export function Stat({ label, value, hint, tone = "default" }: { label: string; value: ReactNode; hint?: string; tone?: "default" | "high" | "med" | "low" }) {
  const color = { default: "text-white", high: "text-risk-high", med: "text-risk-med", low: "text-risk-low" }[tone];
  return (
    <Card className="p-5">
      <div className="label">{label}</div>
      <div className={`mt-2 font-display text-4xl font-bold ${color}`}>{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </Card>
  );
}

export function RiskGauge({ score, level }: { score: number; level: RiskLevel }) {
  const R = 78;
  const C = Math.PI * R;
  const pct = Math.max(0, Math.min(100, score)) / 100;
  const color = RISK_COLOR[level];
  return (
    <div className="relative mx-auto w-[220px]">
      <svg viewBox="0 0 200 120" className="w-full">
        <path d="M 22 100 A 78 78 0 0 1 178 100" fill="none" stroke="#1c2a45" strokeWidth="14" strokeLinecap="round" />
        <path
          d="M 22 100 A 78 78 0 0 1 178 100"
          fill="none"
          stroke={color}
          strokeWidth="14"
          strokeLinecap="round"
          strokeDasharray={`${C * pct} ${C}`}
          style={{ transition: "stroke-dasharray 1s ease-out", filter: `drop-shadow(0 0 8px ${color}88)` }}
        />
      </svg>
      <div className="absolute inset-x-0 bottom-1 text-center">
        <div className="font-display text-5xl font-bold text-white">{score}</div>
        <div className="mt-1">
          <RiskBadge level={level} />
        </div>
      </div>
    </div>
  );
}

export function Pre({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <pre className={`code overflow-x-auto whitespace-pre-wrap ${className}`}>{children}</pre>;
}

export function DiffLines({ before, after }: { before?: string | null; after?: string | null }) {
  return (
    <div className="code space-y-0.5 overflow-x-auto">
      {before && <div className="whitespace-pre-wrap rounded bg-risk-high/10 px-2 text-risk-high">- {before}</div>}
      {after && <div className="whitespace-pre-wrap rounded bg-risk-low/10 px-2 text-risk-low">+ {after}</div>}
    </div>
  );
}
