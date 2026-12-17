import type { GraphEdge, GraphNode } from "../types";

/**
 * Layered left→right layout. Edges point from consumer to provider, so consumers sit on the left and
 * the services they depend on sit further right. Depth = longest path from a root consumer.
 */
export function layoutGraph(nodes: GraphNode[], edges: GraphEdge[], colW = 330, rowH = 150) {
  const depth = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  for (let i = 0; i < nodes.length; i++) {
    let changed = false;
    for (const e of edges) {
      const d = (depth.get(e.source) ?? 0) + 1;
      if (d > (depth.get(e.target) ?? 0) && d < nodes.length) {
        depth.set(e.target, d);
        changed = true;
      }
    }
    if (!changed) break;
  }
  const cols = new Map<number, GraphNode[]>();
  for (const n of nodes) {
    const d = depth.get(n.id) ?? 0;
    cols.set(d, [...(cols.get(d) ?? []), n]);
  }
  const pos = new Map<string, { x: number; y: number }>();
  const maxRows = Math.max(1, ...[...cols.values()].map((c) => c.length));
  for (const [d, list] of cols) {
    const offset = ((maxRows - list.length) * rowH) / 2;
    list.forEach((n, i) => pos.set(n.id, { x: d * colW, y: offset + i * rowH }));
  }
  return pos;
}

export const NODE_COLORS = {
  SOURCE: { stroke: "#a58bff", fill: "rgba(165,139,255,.14)", label: "Changed service" },
  HIGH: { stroke: "#ff5d6c", fill: "rgba(255,93,108,.13)", label: "High risk" },
  MEDIUM: { stroke: "#ffa94d", fill: "rgba(255,169,77,.13)", label: "Medium risk" },
  LOW: { stroke: "#3ddc97", fill: "rgba(61,220,151,.10)", label: "Low / no detected impact" },
} as const;

export function nodeColor(n: GraphNode) {
  return n.impact === "SOURCE" ? NODE_COLORS.SOURCE : NODE_COLORS[n.risk_level];
}
