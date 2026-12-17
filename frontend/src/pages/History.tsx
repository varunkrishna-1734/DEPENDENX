import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Card, Empty, ErrorBox, PageHeader, RiskBadge, Spinner } from "../components/ui";
import { api } from "../services/api";
import type { CompareResult, HistoryItem } from "../types";

export default function History() {
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [cmp, setCmp] = useState<CompareResult | null>(null);
  const [cmpError, setCmpError] = useState<string | null>(null);

  useEffect(() => {
    api.history().then(setItems).catch((e: Error) => setError(e.message));
  }, []);

  function toggle(id: string) {
    setCmp(null);
    setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p.slice(-1), id]));
  }

  async function compare() {
    setCmpError(null);
    try {
      const [a, b] = [...picked].sort();
      setCmp(await api.compare(a, b));
    } catch (e) {
      setCmpError((e as Error).message);
    }
  }

  if (error) return <ErrorBox message={error} />;
  if (!items) return <Spinner />;

  return (
    <>
      <PageHeader eyebrow="Reports" title="Analysis history">
        <button className="btn-primary" disabled={picked.length !== 2} onClick={compare}>Compare selected ({picked.length}/2)</button>
      </PageHeader>

      {items.length === 0 ? (
        <Empty title="No analyses yet">Run one of the sample scenarios or upload your own change to start building history.</Empty>
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full min-w-[820px] text-left text-sm">
            <thead className="bg-black/20 text-xs uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3" />
                <th className="px-3 py-3">Analysis</th>
                <th className="px-3 py-3">Date & time</th>
                <th className="px-3 py-3">Repository / scenario</th>
                <th className="px-3 py-3">Changed services</th>
                <th className="px-3 py-3">Risk</th>
                <th className="px-3 py-3">Report</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5">
              {items.map((r) => (
                <tr key={r.analysis_id} className="transition hover:bg-white/5">
                  <td className="px-4 py-3"><input type="checkbox" checked={picked.includes(r.analysis_id)} onChange={() => toggle(r.analysis_id)} className="accent-sky-400" aria-label={`Select ${r.analysis_id}`} /></td>
                  <td className="px-3 py-3"><Link to={`/results/${r.analysis_id}`} className="font-mono text-rain-300 hover:underline">{r.analysis_id}</Link></td>
                  <td className="px-3 py-3 text-slate-300">{new Date(r.created_at).toLocaleString()}</td>
                  <td className="px-3 py-3 text-slate-300">{r.scenario ?? r.repository}</td>
                  <td className="px-3 py-3 text-slate-300">{r.changed_services.join(", ") || "—"}</td>
                  <td className="px-3 py-3"><span className="mr-2 font-mono text-slate-300">{r.risk_score}</span><RiskBadge level={r.risk_level} /></td>
                  <td className="px-3 py-3 text-xs">
                    <a className="text-rain-300 hover:underline" href={api.reportUrl(r.analysis_id, "md")}>.md</a>
                    <span className="mx-1.5 text-slate-600">·</span>
                    <a className="text-rain-300 hover:underline" href={api.reportUrl(r.analysis_id, "html")}>.html</a>
                    <span className="mx-1.5 text-slate-600">·</span>
                    <a className="text-rain-300 hover:underline" href={api.reportUrl(r.analysis_id, "json")}>.json</a>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      {cmpError && <p className="mt-4 text-sm text-risk-high">{cmpError}</p>}

      {cmp && (
        <Card className="mt-8 animate-fadeup p-6">
          <div className="label">Comparison</div>
          <div className="mt-3 grid items-center gap-4 md:grid-cols-[1fr_auto_1fr]">
            {[cmp.a, cmp.b].map((x, i) => (
              <div key={x.analysis_id} className={i === 1 ? "md:order-3" : ""}>
                <div className="font-mono text-rain-300">{x.analysis_id}</div>
                <div className="text-sm text-slate-400">{x.scenario ?? x.repository}</div>
                <div className="mt-1 flex items-center gap-2"><span className="font-display text-3xl font-bold text-white">{x.risk_score}</span><RiskBadge level={x.risk_level} /></div>
              </div>
            ))}
            <div className="text-center md:order-2">
              <div className={`font-display text-2xl font-bold ${cmp.score_delta > 0 ? "text-risk-high" : cmp.score_delta < 0 ? "text-risk-low" : "text-slate-300"}`}>
                {cmp.score_delta > 0 ? "+" : ""}{cmp.score_delta}
              </div>
              <div className="text-xs text-slate-500">risk score change</div>
            </div>
          </div>

          <div className="label mt-6">Service impact</div>
          <table className="mt-2 w-full text-sm">
            <thead className="text-xs text-slate-500"><tr><th className="pb-2 text-left">Service</th><th className="pb-2 text-left">{cmp.a.analysis_id}</th><th className="pb-2 text-left">{cmp.b.analysis_id}</th></tr></thead>
            <tbody className="divide-y divide-white/5">
              {cmp.services.map((s) => (
                <tr key={s.id} className={s.changed ? "bg-risk-med/5" : ""}>
                  <td className="py-2 text-white">{s.name}</td>
                  <td className="py-2 text-slate-300">{s.a}</td>
                  <td className="py-2 text-slate-300">{s.b}{s.changed && <span className="ml-2 text-xs text-risk-med">changed</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="mt-5 grid gap-5 md:grid-cols-2">
            <div>
              <div className="label mb-1">Only in {cmp.a.analysis_id}</div>
              <ul className="space-y-1 text-sm text-slate-300">{cmp.changes_only_in_a.map((c) => <li key={c}>• {c}</li>)}{cmp.changes_only_in_a.length === 0 && <li className="text-slate-500">—</li>}</ul>
            </div>
            <div>
              <div className="label mb-1">Only in {cmp.b.analysis_id}</div>
              <ul className="space-y-1 text-sm text-slate-300">{cmp.changes_only_in_b.map((c) => <li key={c}>• {c}</li>)}{cmp.changes_only_in_b.length === 0 && <li className="text-slate-500">—</li>}</ul>
            </div>
          </div>
        </Card>
      )}
    </>
  );
}
