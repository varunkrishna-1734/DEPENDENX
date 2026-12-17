import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../services/api";
import type { Sample } from "../types";
import { Card, RiskBadge } from "./ui";

/** One-click demo scenarios: loads the sample e-commerce repository + a prepared diff, then analyses it. */
export function SamplePicker({ compact = false }: { compact?: boolean }) {
  const [samples, setSamples] = useState<Sample[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const nav = useNavigate();

  useEffect(() => {
    api.samples().then(setSamples).catch((e: Error) => setError(e.message));
  }, []);

  async function run(id: string) {
    setBusy(id);
    setError(null);
    try {
      const repo = await api.createSample(id);
      const result = await api.start(repo.repository_id);
      nav(`/analysis/${result.analysis_id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(null);
    }
  }

  if (error && samples.length === 0) return <p className="text-sm text-risk-high">{error}</p>;
  return (
    <div>
      <div className={`grid gap-4 ${compact ? "md:grid-cols-2" : "md:grid-cols-2 xl:grid-cols-4"}`}>
        {samples.map((s) => (
          <Card key={s.id} hover className="flex flex-col p-5">
            <div className="flex items-center justify-between">
              <span className="label">{s.kind}</span>
              <RiskBadge level={s.expected_risk} />
            </div>
            <h3 className="mt-2 font-display text-lg font-semibold text-white">{s.title}</h3>
            <p className="mt-1.5 flex-1 text-sm leading-relaxed text-slate-400">{s.description}</p>
            <button className="btn-ghost mt-4 w-full" disabled={busy !== null} onClick={() => run(s.id)}>
              {busy === s.id ? "Analysing…" : "Run this scenario"}
            </button>
          </Card>
        ))}
      </div>
      {error && <p className="mt-3 text-sm text-risk-high">{error}</p>}
    </div>
  );
}
