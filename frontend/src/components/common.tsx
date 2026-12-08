import { useCallback, useEffect, useState } from "react";
import { ApiError, type Risk, type RunStatus, type Severity } from "../api";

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

export function StatusPill({ status }: { status: RunStatus | string }) {
  return <span className={`pill status-${status.toLowerCase()}`}>{status}</span>;
}

export function SeverityPill({ severity }: { severity: Severity }) {
  return <span className={`pill sev-${severity.toLowerCase()}`}>{severity}</span>;
}

export function RiskBadge({ score, level }: { score: number | null; level: string | null }) {
  if (score === null || level === null) return <span className="pill muted">not scored</span>;
  return (
    <span className={`risk risk-${level.toLowerCase()}`} title="Heuristic ranking aid, not a defect probability">
      {score} <small>{level}</small>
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
