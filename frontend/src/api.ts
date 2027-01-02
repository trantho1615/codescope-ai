// Typed client for the backend /api/v1 endpoints. The development bearer token lives in
// sessionStorage only (cleared with the tab); there is no production login yet (see ADR 0005).

export type Severity = "INFO" | "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type RunStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED" | "SUPERSEDED";

export interface Page<T> {
  items: T[];
  page: number;
  size: number;
  total: number;
}

export interface Repository {
  id: string;
  fullName: string;
  defaultBranch: string;
  pullRequests: number;
}

export interface RunSummaryRef {
  id: string;
  status: RunStatus;
  riskScore: number | null;
  riskLevel: string | null;
}

export interface PullRequestItem {
  id: string;
  number: number;
  title: string;
  state: string;
  headSha: string;
  updatedAt: string;
  latestRun: RunSummaryRef | null;
}

export interface PullRequestDetail {
  id: string;
  number: number;
  title: string;
  state: string;
  headSha: string;
  baseSha: string;
  latestRunId: string | null;
  repositoryId: string;
  repository: string;
  runs: Array<RunSummaryRef & { headSha: string; attempt: number; createdAt: string; completedAt: string | null }>;
}

export interface Risk {
  score: number;
  level: string;
  scoringVersion: string;
  complete: boolean;
  missing: string[];
  components: { impact: number; complexity: number; testRisk: number; staticSeverity: number };
  note: string;
}

export interface Run {
  id: string;
  pullRequestId: string;
  repository: string;
  prNumber: number;
  baseSha: string;
  headSha: string;
  status: RunStatus;
  executionMode: "STATIC" | "STUB";
  attempt: number;
  latest: boolean;
  risk: Risk | null;
  summary: Record<string, number | boolean | string> | null;
  testsExecuted: boolean;
  warnings: string[] | null;
  errorCode: string | null;
  limitations: string;
  createdAt: string;
  completedAt: string | null;
}

export interface Change {
  filePath: string;
  changeType: string;
  symbolKey: string | null;
  symbolType: string | null;
  oldSignature: string | null;
  newSignature: string | null;
  startLine: number | null;
  resolutionStatus: string;
}

export interface GraphNode {
  symbolKey: string;
  nodeType: "METHOD" | "CLASS" | "ENTRYPOINT" | "TEST";
  filePath: string;
  metadata: {
    depth: number;
    resolution: "RESOLVED" | "POSSIBLE";
    changeType: string | null;
    entrypoint?: { httpMethod: string; path: string | null } | null;
    parent?: string | null;
  };
}

export interface GraphEdge {
  source: string;
  target: string;
  edgeType: string;
  resolutionStatus: "RESOLVED" | "POSSIBLE";
  metadata: { via?: string };
}

export interface Evidence {
  evidenceType: string;
  sourceRef: string;
  payload: Record<string, unknown>;
}

export interface Finding {
  id: string;
  ruleId: string | null;
  title: string;
  description: string;
  severity: Severity;
  confidenceLabel: string;
  verificationStatus: string;
  filePath: string | null;
  lineStart: number | null;
  source: "RULE" | "LLM" | "COMBINED";
  latestFeedback: string | null;
  feedbackCount: number;
  evidence: Evidence[];
}

export type TestStatus = "PASS" | "FAIL" | "ERROR" | "TIMEOUT" | "SKIPPED";

export interface TestSelection {
  testIdentifier: string;
  status: TestStatus;
  reason: string;
  selectedBecause: string[];
  /** Present only for tests the isolated runner executed (ADR 0009). */
  durationMs?: number | null;
  exitCode?: number | null;
  logExcerpt?: string | null;
  runnerImageDigest?: string | null;
  /** Base-commit result of a test that failed on the head commit. */
  baseline?: TestStatus | "NOT_PRESENT" | null;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
  ) {
    super(message);
  }
}

const TOKEN_KEY = "codescope.devToken";

export const token = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (value: string) => sessionStorage.setItem(TOKEN_KEY, value),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      Accept: "application/json",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
      Authorization: `Bearer ${token.get() ?? ""}`,
    },
  });
  if (!response.ok) {
    let code = "HTTP_ERROR";
    let message = `Request failed with HTTP ${response.status}`;
    try {
      const body = await response.json();
      code = body.code ?? code;
      message = body.message ?? message;
    } catch {
      // Non-JSON error body: keep the generic message.
    }
    throw new ApiError(response.status, code, message);
  }
  return (await response.json()) as T;
}

const enc = encodeURIComponent;

export const api = {
  repositories: (page = 0) => request<Page<Repository>>(`/api/v1/repositories?page=${page}&size=50`),
  pulls: (repoId: string, page = 0) =>
    request<Page<PullRequestItem>>(`/api/v1/repositories/${enc(repoId)}/pulls?page=${page}&size=50`),
  pull: (prId: string) => request<PullRequestDetail>(`/api/v1/pulls/${enc(prId)}`),
  reanalyze: (prId: string) =>
    request<{ outcome: string; runId: string }>(`/api/v1/pulls/${enc(prId)}/analyses`, { method: "POST" }),
  run: (runId: string) => request<Run>(`/api/v1/analyses/${enc(runId)}`),
  changes: (runId: string) => request<{ items: Change[] }>(`/api/v1/analyses/${enc(runId)}/changes`),
  impact: (runId: string) =>
    request<{ nodes: GraphNode[]; edges: GraphEdge[]; note: string }>(`/api/v1/analyses/${enc(runId)}/impact`),
  findings: (runId: string, page = 0) =>
    request<Page<Finding>>(`/api/v1/analyses/${enc(runId)}/findings?page=${page}&size=50`),
  tests: (runId: string) =>
    request<{ executed: boolean; note: string; tests: TestSelection[] }>(`/api/v1/analyses/${enc(runId)}/tests`),
  feedback: (findingId: string, decision: string) =>
    request<{ id: string }>(`/api/v1/findings/${enc(findingId)}/feedback`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),
};
