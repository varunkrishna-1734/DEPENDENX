import { useMemo } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  Handle,
  MarkerType,
  Position,
  ReactFlow,
  type Edge,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import type { DependencyGraph, GraphNode } from "../types";
import { layoutGraph, nodeColor } from "../lib/graph";

type NodeData = { node: GraphNode; selected: boolean } & Record<string, unknown>;

const IMPACT_TEXT: Record<string, string> = {
  SOURCE: "Changed service",
  DIRECT: "Directly affected",
  INDIRECT: "Indirectly affected",
  NONE: "No detected impact",
};

function ServiceNode({ data }: NodeProps<Node<NodeData>>) {
  const n = data.node;
  const c = nodeColor(n);
  const pulse = n.impact !== "SOURCE" && n.confidence === "CONFIRMED";
  return (
    <div
      className={`min-w-[200px] rounded-2xl px-4 py-3 backdrop-blur ${pulse ? "animate-pulseRing" : ""}`}
      style={{
        background: c.fill,
        border: `1.5px solid ${c.stroke}`,
        boxShadow: data.selected ? `0 0 0 3px ${c.stroke}55` : `0 6px 24px rgba(0,0,0,.4)`,
      }}
    >
      <Handle type="target" position={Position.Left} style={{ background: c.stroke, border: 0 }} />
      <div className="flex items-center gap-2">
        <span className="h-2.5 w-2.5 rounded-full" style={{ background: c.stroke, boxShadow: `0 0 10px ${c.stroke}` }} />
        <span className="font-display text-sm font-semibold text-white">{n.name}</span>
        {n.critical && <span className="rounded bg-white/10 px-1.5 text-[9px] font-bold uppercase text-slate-300">critical</span>}
      </div>
      <div className="mt-1 text-[11px]" style={{ color: c.stroke }}>
        {IMPACT_TEXT[n.impact]}
        {n.impact !== "SOURCE" && n.impact !== "NONE" ? ` · ${n.confidence.toLowerCase()}` : ""}
      </div>
      {n.port && <div className="mt-0.5 font-mono text-[10px] text-slate-500">:{n.port}</div>}
      <Handle type="source" position={Position.Right} style={{ background: c.stroke, border: 0 }} />
    </div>
  );
}

const nodeTypes = { service: ServiceNode };

const EDGE_STYLE = {
  CONFIRMED: { stroke: "#ff5d6c", width: 2.6 },
  POSSIBLE: { stroke: "#ffa94d", width: 2.2 },
  NONE: { stroke: "#4a5d85", width: 1.4 },
} as const;

export function DependencyFlow({
  graph,
  selected,
  onSelect,
  impactedOnly = false,
  height = 520,
}: {
  graph: DependencyGraph;
  selected?: string | null;
  onSelect?: (id: string | null) => void;
  impactedOnly?: boolean;
  height?: number;
}) {
  const { nodes, edges } = useMemo(() => {
    const keep = impactedOnly
      ? new Set(graph.nodes.filter((n) => n.impact !== "NONE").map((n) => n.id))
      : new Set(graph.nodes.map((n) => n.id));
    const gNodes = graph.nodes.filter((n) => keep.has(n.id));
    const gEdges = graph.edges.filter((e) => keep.has(e.source) && keep.has(e.target));
    const pos = layoutGraph(gNodes, gEdges);
    const rfNodes: Node<NodeData>[] = gNodes.map((n) => ({
      id: n.id,
      type: "service",
      position: pos.get(n.id) ?? { x: 0, y: 0 },
      data: { node: n, selected: selected === n.id },
    }));
    const rfEdges: Edge[] = gEdges.map((e) => {
      const s = EDGE_STYLE[e.impacted];
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.kinds.map((k) => k.toUpperCase()).join(" + "),
        animated: e.impacted !== "NONE",
        markerEnd: { type: MarkerType.ArrowClosed, color: s.stroke, width: 18, height: 18 },
        style: { stroke: s.stroke, strokeWidth: s.width, strokeDasharray: e.status === "removed" ? "6 5" : undefined },
        labelStyle: { fill: "#9bd8ff", fontSize: 10, fontWeight: 600 },
        labelBgStyle: { fill: "#0a101c" },
        labelBgPadding: [4, 2],
        labelBgBorderRadius: 4,
      } satisfies Edge;
    });
    return { nodes: rfNodes, edges: rfEdges };
  }, [graph, selected, impactedOnly]);

  return (
    <div style={{ height }} className="overflow-hidden rounded-2xl">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.25 }}
        minZoom={0.4}
        maxZoom={1.6}
        nodesConnectable={false}
        proOptions={{ hideAttribution: true }}
        onNodeClick={(_, n) => onSelect?.(n.id)}
        onPaneClick={() => onSelect?.(null)}
      >
        <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#1c2a45" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}

export function GraphLegend() {
  const items = [
    ["#a58bff", "Changed service"],
    ["#ff5d6c", "High risk – confirmed break"],
    ["#ffa94d", "Medium risk – possible break"],
    ["#3ddc97", "Low / no detected impact"],
  ];
  return (
    <div className="flex flex-wrap gap-x-5 gap-y-2 text-xs text-slate-400">
      {items.map(([c, t]) => (
        <span key={t} className="flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full" style={{ background: c, boxShadow: `0 0 8px ${c}` }} />
          {t}
        </span>
      ))}
      <span className="text-slate-500">Arrows point from the consumer to the service it depends on.</span>
    </div>
  );
}
