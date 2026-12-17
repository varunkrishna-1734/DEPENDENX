import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AnalysisTabs } from "../components/AnalysisTabs";
import { DependencyFlow, GraphLegend } from "../components/DependencyFlow";
import { Card, ConfidenceBadge, ErrorBox, ImpactBadge, PageHeader, RiskBadge, Spinner } from "../components/ui";
import { useAnalysis } from "../hooks/useAnalysis";

export default function Dependencies() {
  const { id } = useParams();
  const { data, error, loading } = useAnalysis(id);
  const [selected, setSelected] = useState<string | null>(null);
  const [onlyImpacted, setOnlyImpacted] = useState(false);

  if (loading) return <Spinner label="Loading graph…" />;
  if (error || !data) return <ErrorBox message={error ?? "Not found"} />;

  const g = data.dependency_graph;
  const svc = data.services.find((s) => s.id === selected);
  const nameOf = (sid: string) => g.nodes.find((n) => n.id === sid)?.name ?? sid;
  const incoming = g.edges.filter((e) => e.target === selected);
  const outgoing = g.edges.filter((e) => e.source === selected);

  return (
    <>
      <PageHeader eyebrow="Step 3 · Dependency visualisation" title="Who depends on whom?">
        <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-300">
          <input type="checkbox" checked={onlyImpacted} onChange={(e) => setOnlyImpacted(e.target.checked)} className="accent-sky-400" />
          Show only impacted services
        </label>
      </PageHeader>
      <AnalysisTabs data={data} />

      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <Card className="p-3">
          <DependencyFlow graph={g} selected={selected} onSelect={setSelected} impactedOnly={onlyImpacted} />
          <div className="px-3 pb-2 pt-3"><GraphLegend /></div>
        </Card>

        <Card className="h-fit p-5">
          {svc ? (
            <div className="animate-fadeup">
              <div className="label">Selected service</div>
              <h3 className="mt-1 font-display text-xl font-bold text-white">{svc.name}</h3>
              <div className="mt-2 flex flex-wrap gap-2">
                <ImpactBadge impact={svc.impact} />
                {svc.impact !== "SOURCE" && svc.impact !== "NONE" && <ConfidenceBadge confidence={svc.confidence} />}
                <RiskBadge level={svc.risk_level} />
              </div>
              <p className="mt-3 text-sm leading-relaxed text-slate-300">{svc.reason}</p>
              {svc.via.length > 0 && <p className="mt-2 text-xs text-slate-500">Propagation path: {svc.via.map(nameOf).join(" → ")}</p>}

              <div className="label mt-5">Depends on</div>
              <ul className="mt-1 space-y-1 text-sm text-slate-300">
                {outgoing.length === 0 && <li className="text-slate-500">nothing</li>}
                {outgoing.map((e) => (
                  <li key={e.id}>{nameOf(e.target)} <span className="text-xs text-slate-500">({e.kinds.join(", ")})</span></li>
                ))}
              </ul>
              <div className="label mt-4">Depended on by</div>
              <ul className="mt-1 space-y-1 text-sm text-slate-300">
                {incoming.length === 0 && <li className="text-slate-500">nobody</li>}
                {incoming.map((e) => (
                  <li key={e.id}>{nameOf(e.source)} <span className="text-xs text-slate-500">({e.kinds.join(", ")})</span></li>
                ))}
              </ul>
            </div>
          ) : (
            <div className="text-sm leading-relaxed text-slate-400">
              <div className="label mb-2">Tip</div>
              Click a service to see why it is (or is not) affected. Red animated edges carry a confirmed break, orange edges a possible one. A
              dependency edge on its own is <strong className="text-white">not</strong> a failure.
            </div>
          )}
        </Card>
      </div>

      <Card className="mt-6 overflow-x-auto p-5">
        <div className="label mb-3">Discovered dependencies ({g.edges.length})</div>
        <table className="w-full min-w-[640px] text-left text-sm">
          <thead className="text-xs text-slate-500">
            <tr><th className="pb-2">Consumer</th><th className="pb-2">Provider</th><th className="pb-2">Through</th><th className="pb-2">Evidence</th></tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {g.edges.map((e) => (
              <tr key={e.id} className="align-top">
                <td className="py-2 text-white">{nameOf(e.source)}</td>
                <td className="py-2 text-white">{nameOf(e.target)}</td>
                <td className="py-2 text-slate-300">{e.contracts.map((c) => c.key).join(", ")}</td>
                <td className="py-2 font-mono text-xs text-slate-500">
                  {e.contracts.filter((c) => c.file).slice(0, 2).map((c) => `${c.file}:${c.line}`).join(" · ")}
                  {e.status !== "existing" && <span className="ml-2 text-risk-med">({e.status} by this change)</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="mt-8 flex justify-end">
        <Link to={`/results/${data.analysis_id}`} className="btn-primary">Next: impact & risk →</Link>
      </div>
    </>
  );
}
