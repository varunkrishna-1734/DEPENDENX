import { Link } from "react-router-dom";
import { Logo } from "../components/Layout";
import { RainToggle } from "../components/RainLayer";
import { Card } from "../components/ui";

const pipeline = [
  ["Repository input", "Upload a ZIP + Git diff, or two ZIPs. Nothing you upload is ever executed."],
  ["Change detection", "AST + OpenAPI + SQL + config parsers find renamed fields, moved endpoints, changed columns."],
  ["Dependency discovery", "HTTP calls, event topics, shared tables and config reveal who talks to whom."],
  ["Impact analysis", "A NetworkX graph walks reverse dependencies for direct and indirect impact."],
  ["Risk assessment", "An explainable 0-100 score with five weighted, visible factors."],
  ["AI explanation", "An LLM explains only evidence the engines found – it may not invent dependencies."],
  ["Test recommendation", "Prioritised unit, integration, contract and schema tests to run before merging."],
  ["Dashboard & report", "Graph, results, history and downloadable Markdown / HTML reports."],
];

const levels = [
  {
    tag: "Level 1 · Core",
    items: ["ZIP / diff upload", "Automatic change detection", "Dependency mapping", "Direct + indirect impact", "Risk classification", "Explained impact", "Recommended tests"],
  },
  {
    tag: "Level 2 · Advanced",
    items: ["Interactive dependency graph", "API contract detection", "Database schema detection", "AI explanations", "Downloadable reports", "Change history + compare"],
  },
  {
    tag: "Level 3 · Innovation",
    items: ["Intelligent test prioritisation (P0–P2)", "Confirmed vs possible vs unlikely impact", "Stale-test detection"],
  },
];

const stack = [
  ["React + Vite + TypeScript", "Interface"],
  ["Tailwind CSS", "Styling"],
  ["React Flow", "Dependency graph"],
  ["Monaco Editor", "Diff viewer"],
  ["Python + FastAPI", "API & analysis"],
  ["Python AST · PyYAML", "Code & config parsing"],
  ["NetworkX", "Impact propagation"],
  ["GitPython", "Git diffs"],
  ["Pydantic", "Input validation"],
  ["PostgreSQL / SQLite", "History"],
  ["Gemini API", "Explanations"],
  ["Pytest", "Engine tests"],
];

export default function Landing() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex h-20 max-w-7xl items-center justify-between px-5">
        <Logo size={32} />
        <div className="flex items-center gap-3">
          <RainToggle />
          <Link to="/dashboard" className="btn-ghost">Open app</Link>
        </div>
      </header>

      {/* hero */}
      <section className="mx-auto grid max-w-7xl items-center gap-12 px-5 pb-20 pt-10 lg:grid-cols-[1.05fr_1fr]">
        <div className="animate-fadeup">
          <div className="chip bg-rain-500/15 text-rain-300 ring-1 ring-rain-400/30">Intelligent microservice change-impact analysis</div>
          <h1 className="mt-5 font-display text-5xl font-bold leading-[1.05] text-white md:text-7xl">
            Detect changes.
            <br />
            <span className="text-gradient">Predict impact.</span>
            <br />
            Prevent failures.
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-slate-300">
            A one-line rename in one microservice can silently break three others. DependenX reads your change, maps who depends on
            it, proves which services actually use the thing you touched, scores the risk and tells you which tests to run{" "}
            <em className="not-italic text-white">before</em> you merge.
          </p>
          <div className="mt-9 flex flex-wrap gap-4">
            <Link to="/dashboard" data-rain-surface className="btn-primary px-7 py-3 text-base">
              Get started →
            </Link>
            <Link to="/repository" className="btn-ghost px-7 py-3 text-base">Analyse a change</Link>
          </div>
        </div>

        <Card className="animate-floaty p-6">
          <div className="label mb-3">Payment Service · API response</div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="code border-risk-high/30">
              <div className="mb-1 text-[10px] uppercase tracking-wider text-risk-high">before</div>
              {"{"}
              <br />
              &nbsp;&nbsp;<span className="text-risk-high">"payment_status"</span>: "success"
              <br />
              {"}"}
            </div>
            <div className="code border-risk-low/30">
              <div className="mb-1 text-[10px] uppercase tracking-wider text-risk-low">after</div>
              {"{"}
              <br />
              &nbsp;&nbsp;<span className="text-risk-low">"status"</span>: "success"
              <br />
              {"}"}
            </div>
          </div>
          <div className="mt-4 space-y-2 text-sm">
            <div className="flex items-center justify-between rounded-lg bg-risk-high/10 px-3 py-2 ring-1 ring-risk-high/30">
              <span className="text-white">Notification Service</span>
              <span className="text-risk-high">still reads payment_status → breaks</span>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-risk-high/10 px-3 py-2 ring-1 ring-risk-high/30">
              <span className="text-white">Order Service</span>
              <span className="text-risk-high">checks payment_status → breaks</span>
            </div>
            <div className="flex items-center justify-between rounded-lg bg-risk-low/10 px-3 py-2 ring-1 ring-risk-low/30">
              <span className="text-white">User Service</span>
              <span className="text-risk-low">no dependency</span>
            </div>
          </div>
        </Card>
      </section>

      {/* problem + solution */}
      <section className="mx-auto grid max-w-7xl gap-6 px-5 pb-20 md:grid-cols-2">
        <Card className="p-8">
          <div className="label text-risk-high">The problem</div>
          <h2 className="mt-2 font-display text-2xl font-bold text-white">Small changes break distant services</h2>
          <p className="mt-3 leading-relaxed text-slate-300">
            The changed service passes its own tests. The failure appears later, in a service whose team never saw the pull request.
            Developers rarely identify every direct and indirect dependency before merging, so broken APIs and failed deployments are
            discovered in production.
          </p>
        </Card>
        <Card className="p-8">
          <div className="label text-risk-low">Our solution</div>
          <h2 className="mt-2 font-display text-2xl font-bold text-white">Evidence-backed impact analysis</h2>
          <p className="mt-3 leading-relaxed text-slate-300">
            DependenX analyses the actual diff, discovers dependencies from code, OpenAPI, SQL and configuration, and separates
            <strong className="text-white"> confirmed</strong> breakages from <strong className="text-white">possible</strong> ones. A dependency alone is not a failure – we show the proof.
          </p>
        </Card>
      </section>

      {/* features */}
      <section className="mx-auto max-w-7xl px-5 pb-20">
        <h2 className="font-display text-3xl font-bold text-white">Main features</h2>
        <div className="mt-6 grid gap-6 md:grid-cols-3">
          {levels.map((l) => (
            <Card key={l.tag} hover className="p-6">
              <div className="label text-rain-400">{l.tag}</div>
              <ul className="mt-4 space-y-2.5 text-sm text-slate-300">
                {l.items.map((i) => (
                  <li key={i} className="flex gap-2.5">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-rain-400" />
                    {i}
                  </li>
                ))}
              </ul>
            </Card>
          ))}
        </div>
      </section>

      {/* how it works */}
      <section className="mx-auto max-w-7xl px-5 pb-20">
        <h2 className="font-display text-3xl font-bold text-white">How it works</h2>
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {pipeline.map(([t, d], i) => (
            <Card key={t} hover className="p-5">
              <div className="font-mono text-xs text-rain-400">{String(i + 1).padStart(2, "0")}</div>
              <div className="mt-2 font-display text-lg font-semibold text-white">{t}</div>
              <p className="mt-2 text-sm leading-relaxed text-slate-400">{d}</p>
            </Card>
          ))}
        </div>
      </section>

      {/* stack */}
      <section className="mx-auto max-w-7xl px-5 pb-20">
        <h2 className="font-display text-3xl font-bold text-white">Technology stack</h2>
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {stack.map(([t, u]) => (
            <Card key={t} className="px-4 py-3.5">
              <div className="text-sm font-semibold text-white">{t}</div>
              <div className="text-xs text-slate-500">{u}</div>
            </Card>
          ))}
        </div>
      </section>

      <section className="mx-auto max-w-4xl px-5 pb-28">
        <Card className="p-10 text-center">
          <h2 className="font-display text-3xl font-bold text-white">See it catch a breaking change in 10 seconds</h2>
          <p className="mx-auto mt-3 max-w-xl text-slate-400">Load the sample e-commerce repository and run the “renamed payment field” scenario.</p>
          <Link to="/dashboard" className="btn-primary mt-7 px-8 py-3 text-base">Get started →</Link>
        </Card>
      </section>
    </div>
  );
}
