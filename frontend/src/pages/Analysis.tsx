import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { DiffEditor } from "@monaco-editor/react";
import "../lib/monaco";
import { AnalysisTabs } from "../components/AnalysisTabs";
import { Card, DiffLines, ErrorBox, PageHeader, SeverityBadge, Spinner } from "../components/ui";
import { useAnalysis } from "../hooks/useAnalysis";
import type { Change, FileChange } from "../types";

const STATUS_STYLE: Record<string, string> = {
  added: "text-risk-low",
  deleted: "text-risk-high",
  modified: "text-risk-med",
  renamed: "text-rain-300",
};

function PatchView({ patch }: { patch: string }) {
  return (
    <pre className="code max-h-[460px] overflow-auto">
      {patch.split("\n").map((l, i) => (
        <div
          key={i}
          className={l.startsWith("+") && !l.startsWith("+++") ? "bg-risk-low/10 text-risk-low" : l.startsWith("-") && !l.startsWith("---") ? "bg-risk-high/10 text-risk-high" : l.startsWith("@@") ? "text-rain-300" : "text-slate-400"}
        >
          {l || " "}
        </div>
      ))}
    </pre>
  );
}

function ChangeCard({ c }: { c: Change }) {
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={c.severity} />
        <span className="chip bg-white/5 text-slate-400 ring-1 ring-white/10">{c.scope_type}</span>
        {c.sources.map((s) => (
          <span key={s} className="chip bg-white/5 text-slate-500 ring-1 ring-white/10">{s}</span>
        ))}
      </div>
      <h3 className="mt-2 font-display text-base font-semibold text-white">{c.title}</h3>
      <p className="mt-1 text-sm leading-relaxed text-slate-400">{c.description}</p>
      {(c.old || c.new) && (
        <div className="mt-3">
          <DiffLines before={c.old} after={c.new} />
        </div>
      )}
      <div className="mt-2 font-mono text-[11px] text-slate-500">
        {c.scope} · {c.file}
        {c.line ? `:${c.line}` : ""}
      </div>
    </Card>
  );
}

export default function Analysis() {
  const { id } = useParams();
  const { data, error, loading } = useAnalysis(id);
  const [sel, setSel] = useState(0);
  const [view, setView] = useState<"diff" | "patch">("diff");

  const files: FileChange[] = data?.files ?? [];
  const file = files[Math.min(sel, Math.max(0, files.length - 1))];
  const grouped = useMemo(() => {
    const order = ["breaking", "potentially_breaking", "non_breaking", "internal"];
    return [...(data?.changes ?? [])].sort((a, b) => order.indexOf(a.severity) - order.indexOf(b.severity));
  }, [data]);

  if (loading) return <Spinner label="Loading analysis…" />;
  if (error || !data) return <ErrorBox message={error ?? "Not found"} action={<Link to="/repository" className="btn-primary">Start an analysis</Link>} />;

  return (
    <>
      <PageHeader eyebrow="Step 2 · Change analysis workspace" title="What changed?">
        <span className="text-sm text-slate-400">{data.summary.files_changed} files · {data.summary.changes_total} detected changes</span>
      </PageHeader>
      <AnalysisTabs data={data} />

      <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
        <Card className="h-fit p-3">
          <div className="label px-2 pb-2 pt-1">Changed files</div>
          {files.length === 0 && <p className="px-2 py-4 text-sm text-slate-500">No file changes.</p>}
          <ul>
            {files.map((f, i) => (
              <li key={f.path}>
                <button
                  onClick={() => setSel(i)}
                  className={`w-full rounded-lg px-2.5 py-2 text-left transition ${i === sel ? "bg-rain-500/15" : "hover:bg-white/5"}`}
                >
                  <div className="truncate font-mono text-xs text-slate-200">{f.path}</div>
                  <div className="mt-0.5 flex items-center gap-2 text-[11px]">
                    <span className={STATUS_STYLE[f.status]}>{f.status}</span>
                    <span className="text-risk-low">+{f.additions}</span>
                    <span className="text-risk-high">−{f.deletions}</span>
                    {f.service && <span className="text-slate-500">{f.service}</span>}
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </Card>

        <Card className="overflow-hidden">
          <div className="flex items-center justify-between border-b border-white/10 px-4 py-2.5">
            <div className="truncate font-mono text-xs text-slate-300">{file?.path ?? "—"}</div>
            <div className="flex rounded-lg border border-white/10 bg-black/30 p-0.5 text-xs">
              {(["diff", "patch"] as const).map((v) => (
                <button key={v} onClick={() => setView(v)} className={`rounded-md px-3 py-1 ${view === v ? "bg-rain-500/25 text-rain-300" : "text-slate-400"}`}>
                  {v === "diff" ? "Side by side" : "Patch"}
                </button>
              ))}
            </div>
          </div>
          {file ? (
            view === "diff" ? (
              <DiffEditor
                key={file.path}
                height="460px"
                theme="vs-dark"
                language={file.language}
                original={file.old}
                modified={file.new}
                loading={<Spinner label="Loading editor…" />}
                options={{ readOnly: true, renderSideBySide: true, minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 12.5, automaticLayout: true }}
              />
            ) : (
              <PatchView patch={file.patch} />
            )
          ) : (
            <p className="p-8 text-slate-500">Select a file.</p>
          )}
          {file?.truncated && <p className="border-t border-white/10 px-4 py-2 text-xs text-risk-med">Large file – content truncated for display.</p>}
        </Card>
      </div>

      <section className="mt-10">
        <h2 className="font-display text-2xl font-bold text-white">Detected changes</h2>
        <p className="mb-4 mt-1 text-sm text-slate-400">API endpoints, response fields, event payloads, function signatures, database columns and configuration values.</p>
        {grouped.length === 0 ? (
          <Card className="p-6 text-slate-400">No functional changes detected in the supported file types (Python, OpenAPI, SQL, config).</Card>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {grouped.map((c) => (
              <ChangeCard key={c.id} c={c} />
            ))}
          </div>
        )}
        {data.notes.length > 0 && (
          <ul className="mt-4 space-y-1 text-xs text-slate-500">
            {data.notes.map((n, i) => (
              <li key={i}>• {n}</li>
            ))}
          </ul>
        )}
        <div className="mt-8 flex justify-end">
          <Link to={`/dependencies/${data.analysis_id}`} className="btn-primary">Next: dependency graph →</Link>
        </div>
      </section>
    </>
  );
}
