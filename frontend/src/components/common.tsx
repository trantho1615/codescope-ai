import { useCallback, useEffect, useState } from "react";
import { ApiError, type Page, type Risk, type RunStatus, type Severity } from "../api";

/** Loads data for `key`; reloads when `key` changes or `reload()` is called. Stale responses are ignored. */
export function useAsync<T>(load: () => Promise<T>, key: string) {
  const [state, setState] = useState<{ data?: T; error?: ApiError | Error; loading: boolean }>({ loading: true });
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let cancelled = false;
    load().then(
      (data) => !cancelled && setState({ data, loading: false }),
      (error: Error) => !cancelled && setState({ error, loading: false }),
    );
    return () => {
      cancelled = true;
    };
    // `load` is a fresh closure each render; `key` captures everything it depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, version]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);
  return { ...state, reload };
}

/** A paged list that grows on demand. Every loaded page is fetched again on reload, so the list stays in step. */
export function usePages<T>(load: (page: number) => Promise<Page<T>>, key: string) {
  const [pages, setPages] = useState(1);
  const state = useAsync(async () => {
    const loaded = await Promise.all(Array.from({ length: pages }, (_, page) => load(page)));
    return { items: loaded.flatMap((p) => p.items), total: loaded[0].total };
  }, `${key}:${pages}`);
  const loadMore = useCallback(() => setPages((n) => n + 1), []);
  return { ...state, loadMore };
}

export function LoadMore({ shown, total, noun, onClick }: {
  shown: number;
  total: number;
  noun: string;
  onClick: () => void;
}) {
  if (shown >= total) return null;
  return (
    <p className="meta">
      <span>{shown} of {total} {noun}</span> <button onClick={onClick}>Load more</button>
    </p>
  );
}

export function Loadable<T>({
  state,
  children,
}: {
  state: { data?: T; error?: Error; loading: boolean };
  children: (data: T) => React.ReactNode;
}) {
  if (state.error) {
    const code = state.error instanceof ApiError ? ` (${state.error.code})` : "";
    return (
      <p className="error" role="alert">
        {state.error.message}
        {code}
      </p>
    );
  }
  if (state.data === undefined) return <p className="muted">Loading…</p>;
  return <>{children(state.data)}</>;
}

/** Run status as plain text; colour is reserved for states that need attention. */
export function RunStatusText({ status }: { status: RunStatus | string }) {
  const lower = status.toLowerCase();
  const pending = lower === "queued" || lower === "running";
  return (
    <span className={`status status-${lower}`}>
      {lower}
      {pending && <span className="status-dots" aria-hidden="true" />}
    </span>
  );
}

/** Severity as small caps text; only HIGH and CRITICAL carry colour. */
export function SeverityText({ severity }: { severity: Severity }) {
  return <span className={`severity severity-${severity.toLowerCase()}`}>{severity.toLowerCase()}</span>;
}

/** Score cut-offs from ADR 0004: LOW < 30 <= MEDIUM < 60 <= HIGH < 80 <= CRITICAL. */
export const RISK_THRESHOLDS = [30, 60, 80] as const;

/**
 * Risk as a number on a 0-100 scale with the level thresholds marked, instead of a coloured badge.
 * `size="lg"` is the run header; the default is a compact table cell.
 */
export function RiskScore({
  score,
  level,
  size = "sm",
}: {
  score: number | null;
  level: string | null;
  size?: "sm" | "lg";
}) {
  if (score === null || level === null) {
    return (
      <span className="risk-none" title="Not scored: the run is queued, running, failed or was superseded">
        —
      </span>
    );
  }
  const width = size === "lg" ? 160 : 56;
  const height = size === "lg" ? 6 : 4;
  const x = (value: number) => (value / 100) * width;
  return (
    <span
      className={`risk-score risk-${size} level-${level.toLowerCase()}`}
      title={`${score}/100, ${level}. Heuristic ranking aid, not a defect probability.`}
    >
      <span className="risk-num">{score}</span>
      {size === "lg" && <span className="risk-max">/100</span>}
      <svg className="risk-gauge" width={width} height={height + 4} aria-hidden="true">
        <rect x={0} y={2} width={width} height={height} className="gauge-track" />
        <rect x={0} y={2} width={x(score)} height={height} className="gauge-fill" />
        {RISK_THRESHOLDS.map((t) => (
          <line key={t} x1={x(t)} x2={x(t)} y1={0} y2={height + 4} className="gauge-tick" />
        ))}
      </svg>
      <span className="risk-level">{level.toLowerCase()}</span>
    </span>
  );
}

const COMPONENT_LABELS: Record<keyof Risk["components"], string> = {
  impact: "Impact (30%)",
  complexity: "Complexity (25%)",
  testRisk: "Test risk (25%)",
  staticSeverity: "Static severity (20%)",
};

export function RiskComponents({ risk }: { risk: Risk }) {
  return (
    <div className="components">
      {(Object.keys(COMPONENT_LABELS) as Array<keyof Risk["components"]>).map((key) => (
        <div key={key} className="component">
          <span>{COMPONENT_LABELS[key]}</span>
          <meter min={0} max={1} value={risk.components[key]} aria-label={COMPONENT_LABELS[key]} />
          <span className="num">{risk.components[key].toFixed(2)}</span>
        </div>
      ))}
      {!risk.complete && <p className="muted">Incomplete score — missing: {risk.missing.join(", ")}.</p>}
      <p className="muted">{risk.note}</p>
    </div>
  );
}

export const shortSha = (sha: string) => sha.slice(0, 8);
