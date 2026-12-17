import { Fragment, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AnalysisTabs } from "../components/AnalysisTabs";
import { Card, ConfidenceBadge, ErrorBox, ImpactBadge, PageHeader, RiskBadge, RiskGauge, Spinner, Stat } from "../components/ui";
import { useAnalysis } from "../hooks/useAnalysis";
import { api } from "../services/api";

export default function Results() {
  const { id } = useParams();
  const { data, error, loading } = useAnalysis(id);
  const [open, setOpen] = useState<string | null>(null);

  if (loading) return <Spinner label="Loading results…" />;
  if (error || !data) return <ErrorBox message={error ?? "Not found"} />;
  const s = data.summary;

  return (
    <>
      <PageHeader eyebrow="Step 4 · Impact analysis results" title="What may break?">
        <a href={api.reportUrl(data.analysis_id, "md")} className="btn-ghost">Report .md</a>
        <a href={api.reportUrl(data.analysis_id, "html")} className="btn-ghost">Report .html</a>
      </PageHeader>
      <AnalysisTabs data={data} />

      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <Card className="p-6">
          <div className="label mb-3 text-center">Risk score</div>
          <RiskGauge score={data.risk.score} level={data.risk.level} />
          <p className="mt-5 text-center text-xs leading-relaxed text-slate-500">{data.risk.note}</p>
        </Card>

        <Card className="p-6">
          <div className="label mb-4">Why this score</div>
          <div className="space-y-4">
            {data.risk.factors.map((f) => (
              <div key={f.key}>
                <div className="flex items-baseline justify-between text-sm">
                  <span className="font-medium text-white">{f.label}</span>
                  <span className="font-mono text-slate-300">{f.points} / {f.weight}</span>
                </div>
                <div className="mt-1.5 h-2 overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-rain-400 to-violet-400 transition-all duration-1000"
                    style={{ width: `${(f.points / f.weight) * 100}%` }}
                  />
                </div>
                <p className="mt-1 text-xs text-slate-500">{f.explanation}</p>
              </div>
            ))}
          </div>
        </Card>
      </div>

      <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Breaking changes" value={s.breaking} tone={s.breaking ? "high" : "default"} hint={`${s.potentially_breaking} potentially breaking`} />
        <Stat label="Non-breaking" value={s.non_breaking} tone="low" hint={`${s.internal} internal-only`} />
        <Stat label="Directly affected" value={s.direct} tone={s.direct ? "med" : "default"} />
        <Stat label="Indirectly affected" value={s.indirect} tone={s.indirect ? "med" : "default"} />
      </div>

      <Card className="mt-6 overflow-hidden">
        <div className="border-b border-white/10 px-6 py-4">
          <div className="label">Service impact</div>
          <p className="mt-1 text-sm text-slate-400">
            Confirmed = we found a reference to the changed element. Possible = it may break. Unlikely = it depends on the service but no use of the
            changed element was found. <strong className="text-slate-200">A dependency does not automatically mean a failure.</strong>
          </p>
        </div>
        <table className="w-full text-left text-sm">
          <thead className="bg-black/20 text-xs uppercase tracking-wide text-slate-500">
            <tr><th className="px-6 py-3">Service</th><th className="px-3 py-3">Impact</th><th className="px-3 py-3">Status</th><th className="px-3 py-3">Risk</th><th className="px-6 py-3">Reason</th></tr>
          </thead>
          <tbody className="divide-y divide-white/5">
            {data.services.map((sv) => (
              <Fragment key={sv.id}>
                <tr onClick={() => setOpen(open === sv.id ? null : sv.id)} className="cursor-pointer align-top transition hover:bg-white/5">
                  <td className="px-6 py-3.5 font-medium text-white">{sv.name}</td>
                  <td className="px-3 py-3.5"><ImpactBadge impact={sv.impact} /></td>
                  <td className="px-3 py-3.5">{sv.impact === "SOURCE" || sv.impact === "NONE" ? <span className="text-slate-600">—</span> : <ConfidenceBadge confidence={sv.confidence} />}</td>
                  <td className="px-3 py-3.5"><RiskBadge level={sv.risk_level} /></td>
                  <td className="px-6 py-3.5 text-slate-300">{sv.reason}</td>
                </tr>
                {open === sv.id && (
                  <tr className="bg-black/20">
                    <td colSpan={5} className="px-6 py-4">
                      {sv.evidence.length === 0 ? (
                        <span className="text-sm text-slate-500">No code evidence recorded for this service.</span>
                      ) : (
                        <ul className="space-y-1.5">
                          {sv.evidence.map((e, i) => (
                            <li key={i} className="font-mono text-xs">
                              <span className="text-rain-300">{e.file}:{e.line}</span>
                              <span className="ml-3 text-slate-400">{e.snippet}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                      {sv.via.length > 0 && <div className="mt-2 text-xs text-slate-500">Reached through: {sv.via.join(" → ")}</div>}
                    </td>
                  </tr>
                )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </Card>

      <div className="mt-8 flex justify-end">
        <Link to={`/recommendations/${data.analysis_id}`} className="btn-primary">Next: AI recommendations →</Link>
      </div>
    </>
  );
}
