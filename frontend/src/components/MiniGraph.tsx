import type { DependencyGraph } from "../types";
import { layoutGraph, nodeColor } from "../lib/graph";

/** Lightweight SVG overview used on the dashboard (no React Flow needed). */
export function MiniGraph({ graph }: { graph: DependencyGraph }) {
  const colW = 190;
  const rowH = 78;
  const pos = layoutGraph(graph.nodes, graph.edges, colW, rowH);
  const xs = [...pos.values()].map((p) => p.x);
  const ys = [...pos.values()].map((p) => p.y);
  const w = Math.max(...xs, 0) + 150;
  const h = Math.max(...ys, 0) + 50;
  const P = 14;
  const edgeColor = { CONFIRMED: "#ff5d6c", POSSIBLE: "#ffa94d", NONE: "#3b4d72" } as const;
  return (
    <svg viewBox={`${-P} ${-P} ${w + P * 2} ${h + P * 2}`} className="w-full" role="img" aria-label="Dependency overview">
      <defs>
        {Object.entries(edgeColor).map(([k, c]) => (
          <marker key={k} id={`mg-${k}`} viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" fill={c} />
          </marker>
        ))}
      </defs>
      {graph.edges.map((e) => {
        const a = pos.get(e.source);
        const b = pos.get(e.target);
        if (!a || !b) return null;
        return (
          <line
            key={e.id}
            x1={a.x + 150}
            y1={a.y + 17}
            x2={b.x}
            y2={b.y + 17}
            stroke={edgeColor[e.impacted]}
            strokeWidth={e.impacted === "NONE" ? 1.2 : 2}
            markerEnd={`url(#mg-${e.impacted})`}
            opacity={0.9}
          />
        );
      })}
      {graph.nodes.map((n) => {
        const p = pos.get(n.id)!;
        const c = nodeColor(n);
        return (
          <g key={n.id} transform={`translate(${p.x} ${p.y})`}>
            <rect width="150" height="34" rx="10" fill={c.fill} stroke={c.stroke} strokeWidth="1.4" />
            <circle cx="14" cy="17" r="4" fill={c.stroke} />
            <text x="26" y="21" fontSize="11" fill="#e8f1ff" fontFamily="Space Grotesk, sans-serif" fontWeight="600">
              {n.name}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
