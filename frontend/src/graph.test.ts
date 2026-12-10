import type { GraphEdge, GraphNode } from "./api";
import { COLUMN_WIDTH, layout, shortLabel } from "./graph";

const node = (key: string, depth: number, nodeType: GraphNode["nodeType"] = "METHOD"): GraphNode => ({
  symbolKey: key,
  nodeType,
  filePath: "src/A.java",
  metadata: { depth, resolution: "RESOLVED", changeType: depth === 0 ? "MODIFY" : null },
});

describe("graph layout", () => {
  it("shortens fully qualified keys", () => {
    expect(shortLabel("com.acme.Foo#bar(java.lang.String,int)")).toBe("Foo#bar(String,int)");
    expect(shortLabel("com.acme.Outer.Inner")).toBe("Inner");
  });

  it("places nodes in columns by depth and keeps edges between placed nodes only", () => {
    const nodes = [node("p.B#b()", 1), node("p.A#a()", 0), node("p.C#c()", 1)];
    const edges: GraphEdge[] = [
      { source: "p.B#b()", target: "p.A#a()", edgeType: "CALLS", resolutionStatus: "RESOLVED", metadata: {} },
      { source: "p.X#x()", target: "p.A#a()", edgeType: "CALLS", resolutionStatus: "POSSIBLE", metadata: {} },
    ];
    const result = layout(nodes, edges);
    const byKey = Object.fromEntries(result.nodes.map((n) => [n.symbolKey, n]));
    expect(byKey["p.B#b()"].x - byKey["p.A#a()"].x).toBe(COLUMN_WIDTH);
    expect(byKey["p.B#b()"].y).toBeLessThan(byKey["p.C#c()"].y);
    expect(result.edges).toHaveLength(1);
    expect(result.width).toBeGreaterThan(COLUMN_WIDTH * 2);
  });

  it("handles an empty graph", () => {
    expect(layout([], []).nodes).toEqual([]);
  });
});
