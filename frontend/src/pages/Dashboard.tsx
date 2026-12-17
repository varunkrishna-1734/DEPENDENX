import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { MiniGraph } from "../components/MiniGraph";
import { SamplePicker } from "../components/SamplePicker";
import { Card, ErrorBox, PageHeader, RiskBadge, Spinner, Stat } from "../components/ui";
import { api } from "../services/api";
import type { DashboardData } from "../types";

export default function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.dashboard().then(setData).catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <ErrorBox message={error} />;
  if (!data) return <Spinner />;
  const l = data.latest;

  return (
    <>
      <PageHeader eyebrow="Overview" title="Dashboard">
        <Link to="/repository" className="btn-primary">+ New analysis</Link>
      </PageHeader>

      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Total services" value={l?.services_total ?? "–"} hint="Discovered in the latest repository" />
        <Stat label="Changes detected" value={l?.changes_total ?? "–"} hint="Contract / schema / config changes" />
        <Stat label="Affected services" value={l?.affected_total ?? "–"} hint="Confirmed or possible impact" tone={l && l.affected_total > 0 ? "med" : "default"} />
        <Stat label="High-risk changes" value={data.totals.high_risk} hint={`${data.totals.analyses} analyses in total`} tone={data.totals.high_risk > 0 ? "high" : "default"} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-[1.4fr_1fr]">
        <Card className="p-6">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <div className="label">Dependency overview</div>
              <div className="text-sm text-slate-400">{l ? `Latest analysis ${l.analysis_id}` : "No analysis yet"}</div>
            </div>
            {l && <RiskBadge level={l.risk_level} />}
          </div>
          {l ? (
            <>
              <MiniGraph graph={l.graph} />
              <Link to={`/dependencies/${l.analysis_id}`} className="mt-3 inline-block text-sm text-rain-300 hover:underline">Open the interactive graph →</Link>
            </>
          ) : (
            <p className="py-10 text-center text-slate-400">Run a scenario below and the service graph appears here.</p>
          )}
        </Card>

        <Card className="p-6">
          <div className="label mb-3">Recent analyses</div>
          {data.recent.length === 0 && <p className="py-6 text-sm text-slate-400">Nothing analysed yet.</p>}
          <ul className="divide-y divide-white/5">
            {data.recent.map((r) => (
              <li key={r.analysis_id}>
                <Link to={`/results/${r.analysis_id}`} className="flex items-center justify-between gap-3 py-3 transition hover:bg-white/5">
                  <div>
                    <div className="font-mono text-sm text-rain-300">{r.analysis_id}</div>
                    <div className="text-xs text-slate-500">{r.scenario ?? r.repository} · {r.changed_services.join(", ") || "no change"}</div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm text-slate-300">{r.risk_score}</span>
                    <RiskBadge level={r.risk_level} />
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <section className="mt-10">
        <div className="mb-4">
          <div className="label text-rain-400">Sample e-commerce repository</div>
          <h2 className="font-display text-2xl font-bold text-white">Run a prepared scenario</h2>
          <p className="mt-1 text-sm text-slate-400">Order, Payment, Notification and User services with real code. Each scenario is a real Git diff that gets analysed by the engines.</p>
        </div>
        <SamplePicker />
      </section>
    </>
  );
}
