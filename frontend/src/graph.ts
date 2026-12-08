import type { GraphEdge, GraphNode } from "./api";

export interface PlacedNode extends GraphNode {
  x: number;
  y: number;
  label: string;
}

export interface Layout {
  nodes: PlacedNode[];
  edges: Array<GraphEdge & { x1: number; y1: number; x2: number; y2: number }>;
  width: number;
  height: number;
}

export const COLUMN_WIDTH = 260;
export const ROW_HEIGHT = 56;
const PADDING = 24;

/** "com.acme.Foo#bar(java.lang.String)" -> "Foo#bar(String)" */
export function shortLabel(key: string): string {
  const [owner, member] = key.split("#");
  const simple = owner.split(".").pop() ?? owner;
  if (!member) return simple;
  const shortened = member.replace(/[\w.]+\.(\w+)/g, "$1");
  return `${simple}#${shortened}`;
}

/**
 * Layered layout: column = BFS depth from the change (changed code on the left, callers to the right),
 * rows sorted by key for stable output. Deterministic, so it is unit-testable and diff-friendly.
 */
export function layout(nodes: GraphNode[], edges: GraphEdge[]): Layout {
  const columns = new Map<number, GraphNode[]>();
  for (const node of nodes) {
    const depth = node.metadata.depth ?? 0;
    columns.set(depth, [...(columns.get(depth) ?? []), node]);
  }
  const placed: PlacedNode[] = [];
  let maxRows = 0;
  for (const depth of [...columns.keys()].sort((a, b) => a - b)) {
    const column = (columns.get(depth) ?? []).sort((a, b) => a.symbolKey.localeCompare(b.symbolKey));
    maxRows = Math.max(maxRows, column.length);
    column.forEach((node, row) =>
      placed.push({
        ...node,
        x: PADDING + depth * COLUMN_WIDTH,
        y: PADDING + row * ROW_HEIGHT,
        label: shortLabel(node.symbolKey),
      }),
    );
  }
  const byKey = new Map(placed.map((n) => [n.symbolKey, n]));
  const placedEdges = edges
    .filter((e) => byKey.has(e.source) && byKey.has(e.target))
    .map((e) => {
      const source = byKey.get(e.source)!;
      const target = byKey.get(e.target)!;
      return { ...e, x1: target.x + 200, y1: target.y + 18, x2: source.x, y2: source.y + 18 };
    });
  const depthCount = columns.size === 0 ? 0 : Math.max(...columns.keys()) + 1;
  return {
    nodes: placed,
    edges: placedEdges,
    width: PADDING * 2 + Math.max(1, depthCount) * COLUMN_WIDTH,
    height: PADDING * 2 + Math.max(1, maxRows) * ROW_HEIGHT,
  };
}
