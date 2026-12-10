import type { GraphEdge, GraphNode } from "../api";
import { layout } from "../graph";

const NODE_WIDTH = 200;
const NODE_HEIGHT = 36;

export function ImpactGraph({ nodes, edges }: { nodes: GraphNode[]; edges: GraphEdge[] }) {
  if (nodes.length === 0) return <p className="muted">No changed symbols, so there is no impact graph.</p>;
  const placed = layout(nodes, edges);
  return (
    <div className="graph-scroll">
      <svg width={placed.width} height={placed.height} role="img" aria-label="Impact graph">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="6" markerHeight="6" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" fill="#64748b" />
          </marker>
        </defs>
        {placed.edges.map((e) => (
          <line
            key={`${e.source}->${e.target}`}
            x1={e.x2}
            y1={e.y2}
            x2={e.x1}
            y2={e.y1}
            className={`edge ${e.resolutionStatus === "POSSIBLE" ? "possible" : ""}`}
            markerEnd="url(#arrow)"
          >
            <title>{`${e.source} → ${e.target} (${e.edgeType}, ${e.resolutionStatus}, via ${e.metadata.via ?? "?"})`}</title>
          </line>
        ))}
        {placed.nodes.map((n) => (
          <g key={n.symbolKey} transform={`translate(${n.x},${n.y})`} className={`node node-${n.nodeType.toLowerCase()}`}>
            <rect
              width={NODE_WIDTH}
              height={NODE_HEIGHT}
              rx={6}
              className={n.metadata.changeType ? "changed" : n.metadata.resolution === "POSSIBLE" ? "possible" : ""}
            />
            <text x={8} y={15}>
              {n.label.length > 30 ? `${n.label.slice(0, 29)}…` : n.label}
            </text>
            <text x={8} y={29} className="sub">
              {n.metadata.changeType
                ? `changed: ${n.metadata.changeType}`
                : n.metadata.entrypoint
                  ? `${n.metadata.entrypoint.httpMethod} ${n.metadata.entrypoint.path ?? "?"}`
                  : `${n.nodeType.toLowerCase()} · depth ${n.metadata.depth}`}
            </text>
            <title>{n.symbolKey}</title>
          </g>
        ))}
      </svg>
      <p className="muted legend">
        Left: changed code. Right: callers that may be affected. Dashed: possible (unresolved, override or
        name-matched) dependency. Arrows point from caller to callee.
      </p>
    </div>
  );
}
