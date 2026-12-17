import { useRef, useState, type DragEvent } from "react";
import { useNavigate } from "react-router-dom";
import { SamplePicker } from "../components/SamplePicker";
import { Card, PageHeader } from "../components/ui";
import { api } from "../services/api";
import type { RepoInfo } from "../types";

function Drop({ label, hint, file, onFile, accept }: { label: string; hint: string; file: File | null; onFile: (f: File | null) => void; accept: string }) {
  const ref = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    onFile(e.dataTransfer.files?.[0] ?? null);
  };
  return (
    <div
      onClick={() => ref.current?.click()}
      onDragOver={(e) => { e.preventDefault(); setOver(true); }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
      className={`cursor-pointer rounded-xl border-2 border-dashed p-5 text-center transition ${over ? "border-rain-400 bg-rain-500/10" : "border-white/15 hover:border-rain-400/60"}`}
    >
      <input ref={ref} type="file" accept={accept} className="hidden" onChange={(e) => onFile(e.target.files?.[0] ?? null)} />
      <div className="text-sm font-semibold text-white">{label}</div>
      <div className="mt-1 text-xs text-slate-500">{file ? <span className="text-rain-300">{file.name} · {(file.size / 1024).toFixed(0)} KB</span> : hint}</div>
    </div>
  );
}

export default function Repository() {
  const nav = useNavigate();
  const [mode, setMode] = useState<"diff" | "zip">("diff");
  const [name, setName] = useState("");
  const [base, setBase] = useState<File | null>(null);
  const [head, setHead] = useState<File | null>(null);
  const [diffFile, setDiffFile] = useState<File | null>(null);
  const [diffText, setDiffText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [repo, setRepo] = useState<RepoInfo | null>(null);
  const [source, setSource] = useState("");

  async function upload() {
    setError(null);
    if (!base) return setError("Choose the base repository ZIP first.");
    if (mode === "zip" && !head) return setError("Choose the changed (head) repository ZIP.");
    if (mode === "diff" && !diffFile && !diffText.trim()) return setError("Upload a .diff / .patch file or paste the diff.");
    const form = new FormData();
    form.append("name", name || base.name.replace(/\.zip$/i, ""));
    form.append("base_zip", base);
    if (mode === "zip" && head) form.append("head_zip", head);
    if (mode === "diff") {
      if (diffFile) form.append("diff", diffFile);
      else form.append("diff_text", diffText);
    }
    setBusy(true);
    try {
      const info = await api.upload(form);
      setRepo(info);
      setSource(info.changed_services.length === 1 ? info.changed_services[0] : "");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function start() {
    if (!repo) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.start(repo.repository_id, source || null);
      nav(`/analysis/${res.analysis_id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader eyebrow="Step 1" title="Connect a repository" />

      <div className="grid gap-6 lg:grid-cols-[1fr_1.4fr]">
        <Card className="p-6 opacity-80">
          <div className="flex items-center justify-between">
            <div className="label">Option A</div>
            <span className="chip bg-white/5 text-slate-400 ring-1 ring-white/10">Planned · Level 3</span>
          </div>
          <h2 className="mt-2 font-display text-xl font-semibold text-white">GitHub repository</h2>
          <ol className="mt-3 list-decimal space-y-1.5 pl-5 text-sm text-slate-400">
            <li>Connect GitHub</li>
            <li>Select a repository</li>
            <li>Select a branch</li>
            <li>Select a commit or pull request</li>
            <li>Start analysis</li>
          </ol>
          <button className="btn-ghost mt-5 w-full" disabled>Connect GitHub (after the ZIP/diff prototype)</button>
          <p className="mt-3 text-xs text-slate-500">The prototype starts with ZIP and diff uploads, as planned; GitHub OAuth and pull-request checks are the next increment.</p>
        </Card>

        <Card className="p-6">
          <div className="label">Option B</div>
          <h2 className="mt-2 font-display text-xl font-semibold text-white">Upload code changes</h2>

          {!repo ? (
            <>
              <div className="mt-4 inline-flex rounded-xl border border-white/10 bg-black/30 p-1 text-sm">
                {([["diff", "Base ZIP + Git diff"], ["zip", "Base ZIP + changed ZIP"]] as const).map(([k, t]) => (
                  <button key={k} onClick={() => setMode(k)} className={`rounded-lg px-4 py-1.5 transition ${mode === k ? "bg-rain-500/25 text-rain-300" : "text-slate-400 hover:text-white"}`}>{t}</button>
                ))}
              </div>

              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Repository name (optional)"
                className="mt-4 w-full rounded-xl border border-white/10 bg-black/30 px-4 py-2.5 text-sm text-white placeholder:text-slate-500 focus:border-rain-400 focus:outline-none"
              />

              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <Drop label="Base repository (.zip)" hint="One folder per microservice" file={base} onFile={setBase} accept=".zip" />
                {mode === "zip" ? (
                  <Drop label="Changed repository (.zip)" hint="The same repo after your change" file={head} onFile={setHead} accept=".zip" />
                ) : (
                  <Drop label="Git diff (.diff / .patch)" hint="Output of git diff" file={diffFile} onFile={setDiffFile} accept=".diff,.patch,.txt" />
                )}
              </div>
              {mode === "diff" && (
                <textarea
                  value={diffText}
                  onChange={(e) => setDiffText(e.target.value)}
                  placeholder="…or paste the unified diff here"
                  rows={5}
                  className="code mt-3 w-full resize-y focus:border-rain-400 focus:outline-none"
                />
              )}
              <p className="mt-3 text-xs text-slate-500">Archives are size-limited and safely extracted; only source and config files are read. Uploaded code is never executed.</p>
              <button className="btn-primary mt-5" onClick={upload} disabled={busy}>{busy ? "Uploading…" : "Upload & detect services"}</button>
            </>
          ) : (
            <div className="mt-4 animate-fadeup">
              <div className="rounded-xl border border-risk-low/30 bg-risk-low/10 p-4 text-sm text-slate-200">
                <div className="font-semibold text-risk-low">{repo.name} uploaded</div>
                <div className="mt-1 text-slate-300">{repo.services.length} services found · {repo.changed_files.length} changed files</div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {repo.services.map((s) => (
                    <span key={s.id} className={`chip ring-1 ${repo.changed_services.includes(s.id) ? "bg-violet-500/15 text-violet-300 ring-violet-400/40" : "bg-white/5 text-slate-400 ring-white/10"}`}>{s.name}</span>
                  ))}
                </div>
              </div>
              <label className="label mt-5 block">Source service</label>
              <select value={source} onChange={(e) => setSource(e.target.value)} className="mt-2 w-full rounded-xl border border-white/10 bg-black/30 px-4 py-2.5 text-sm text-white focus:border-rain-400 focus:outline-none">
                <option value="">All changed services</option>
                {repo.changed_services.map((s) => (
                  <option key={s} value={s}>{repo.services.find((x) => x.id === s)?.name ?? s}</option>
                ))}
              </select>
              <div className="mt-5 flex gap-3">
                <button className="btn-primary" onClick={start} disabled={busy}>{busy ? "Analysing…" : "Start analysis"}</button>
                <button className="btn-ghost" onClick={() => setRepo(null)} disabled={busy}>Back</button>
              </div>
            </div>
          )}
          {error && <p className="mt-4 rounded-lg bg-risk-high/10 px-3 py-2 text-sm text-risk-high">{error}</p>}
        </Card>
      </div>

      <section className="mt-12">
        <h2 className="font-display text-2xl font-bold text-white">Or use the prepared sample repository</h2>
        <p className="mb-4 mt-1 text-sm text-slate-400">No files needed – pick a scenario and DependenX analyses the real diff.</p>
        <SamplePicker />
      </section>
    </>
  );
}
