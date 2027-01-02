import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { App } from "./App";

const RUN = "0f8fad5b-d9cb-469f-a165-70867728950e";
const FINDING = "7c9e6679-7425-40de-944b-e07fc1f90ae7";

const responses: Record<string, unknown> = {
  [`/api/v1/analyses/${RUN}`]: {
    id: RUN, pullRequestId: RUN, repository: "acme/orders", prNumber: 7, baseSha: "a".repeat(40),
    headSha: "b".repeat(40), status: "COMPLETED", executionMode: "STATIC", attempt: 1, latest: false,
    risk: { score: 33, level: "MEDIUM", scoringVersion: "heuristic-v1", complete: false, missing: ["testExecution"],
      components: { impact: 0.3, complexity: 0.1, testRisk: 0.5, staticSeverity: 0.5 },
      note: "Heuristic ranking aid, not a probability of a defect." },
    summary: {}, testsExecuted: false, warnings: [], errorCode: null,
    limitations: "Static analysis only: tests were not executed.", createdAt: "2026-12-08T00:00:00Z", completedAt: null,
  },
  [`/api/v1/analyses/${RUN}/changes`]: { items: [] },
  [`/api/v1/analyses/${RUN}/impact`]: { nodes: [], edges: [], note: "" },
  [`/api/v1/analyses/${RUN}/findings?page=0&size=50`]: {
    page: 0, size: 50, total: 1,
    items: [{ id: FINDING, ruleId: "ENTRYPOINT_IMPACTED", title: "Endpoint potentially affected: POST /orders",
      description: "d", severity: "MEDIUM", confidenceLabel: "MEDIUM", verificationStatus: "HYPOTHESIS",
      filePath: "src/A.java", lineStart: 3, source: "RULE", latestFeedback: null, feedbackCount: 0, evidence: [] }],
  },
  [`/api/v1/analyses/${RUN}/tests`]: {
    executed: false, note: "Selected tests were not run.",
    tests: [{ testIdentifier: "p.ATest#t()", status: "SKIPPED", reason: "r", selectedBecause: [] }],
  },
};

describe("run report", () => {
  beforeEach(() => {
    sessionStorage.setItem("codescope.devToken", "token-123");
    window.history.pushState(null, "", `/runs/${RUN}`);
  });

  it("shows the score as incomplete, historical status and unexecuted tests", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (init?.method === "POST") return new Response(JSON.stringify({ id: "x" }), { status: 201 });
      return new Response(JSON.stringify(responses[url]), { status: responses[url] ? 200 : 404 });
    });
    render(<App />);
    expect(await screen.findByText(/Endpoint potentially affected/)).toBeInTheDocument();
    expect(screen.getByText(/Incomplete score/)).toHaveTextContent("testExecution");
    expect(screen.getByText(/historical run/)).toBeInTheDocument();
    expect(screen.getByText("HYPOTHESIS")).toBeInTheDocument();
    expect(screen.getByText("skipped")).toBeInTheDocument();
    expect(screen.getByTitle(/33\/100, MEDIUM/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "false positive" }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith(`/findings/${FINDING}/feedback`))).toBe(true));
    const post = calls.find((c) => c.init?.method === "POST")!;
    expect(JSON.parse(post.init!.body as string)).toEqual({ decision: "FALSE_POSITIVE" });
    expect((post.init!.headers as Record<string, string>).Authorization).toBe("Bearer token-123");
  });

  it("reaches findings after the first page and names the commit used as the base", async () => {
    const finding = (i: number) => ({ id: `f${i}`, ruleId: "R", title: `Finding ${i}`, description: "d",
      severity: "LOW", confidenceLabel: "LOW", verificationStatus: "STATIC_SUPPORTED", filePath: null, lineStart: null,
      source: "RULE", latestFeedback: null, feedbackCount: 0, evidence: [] });
    const run = `/api/v1/analyses/${RUN}`;
    const pages: Record<string, unknown> = {
      ...responses,
      [run]: { ...(responses[run] as object), summary: { mergeBaseSha: "c".repeat(40) } },
      [`${run}/findings?page=0&size=50`]: { page: 0, size: 50, total: 51, items: Array.from({ length: 50 }, (_, i) => finding(i)) },
      [`${run}/findings?page=1&size=50`]: { page: 1, size: 50, total: 51, items: [finding(50)] },
    };
    vi.stubGlobal("fetch", async (url: string) =>
      new Response(JSON.stringify(pages[url]), { status: pages[url] ? 200 : 404 }));
    render(<App />);
    expect(await screen.findByText("Finding 49")).toBeInTheDocument();
    expect(screen.getByText("50 of 51 findings")).toBeInTheDocument();
    expect(screen.getByText(/branched off at/)).toHaveTextContent("ccccccc");
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    expect(await screen.findByText("Finding 50")).toBeInTheDocument();
    expect(screen.getByText("Finding 0")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more" })).not.toBeInTheDocument();
  });

  it("asks for a token before calling the API", () => {
    sessionStorage.clear();
    render(<App />);
    expect(screen.getByText("Development access")).toBeInTheDocument();
  });
});
