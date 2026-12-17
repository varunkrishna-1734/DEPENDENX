import { NavLink } from "react-router-dom";
import type { AnalysisResult } from "../types";
import { RiskBadge } from "./ui";

const steps = [
  { path: "analysis", label: "1 · Changes" },
  { path: "dependencies", label: "2 · Dependency graph" },
  { path: "results", label: "3 · Impact & risk" },
  { path: "recommendations", label: "4 · AI recommendations" },
];

export function AnalysisTabs({ data }: { data: AnalysisResult }) {
  return (
    <div data-rain-surface className="glass mb-8 flex flex-wrap items-center justify-between gap-3 px-4 py-3">
      <div className="flex items-center gap-3 text-sm">
        <span className="font-mono text-rain-300">{data.analysis_id}</span>
        <span className="text-slate-400">{data.repository.name}</span>
        <RiskBadge level={data.risk_level} />
      </div>
      <nav className="flex flex-wrap gap-1">
        {steps.map((s) => (
          <NavLink
            key={s.path}
            to={`/${s.path}/${data.analysis_id}`}
            className={({ isActive }) =>
              `rounded-lg px-3 py-1.5 text-sm transition ${isActive ? "bg-rain-500/20 text-rain-300" : "text-slate-400 hover:text-white"}`
            }
          >
            {s.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}
