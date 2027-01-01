import type { TestSelection } from "../api";

function duration(ms: number | null | undefined): string | null {
  if (ms == null) return null;
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms} ms`;
}

/** Verdict shown next to a failed test; only a base PASS makes it a regression of this change (spec §6.7). */
function verdict(t: TestSelection): { label: string; className: string; detail: string } | null {
  if (t.status !== "FAIL") return null;
  switch (t.baseline) {
    case "PASS":
      return { label: "regression", className: "verdict regression", detail: "passed on base, fails with this change" };
    case "FAIL":
      return { label: "already failing", className: "verdict", detail: "also fails on base" };
    case "NOT_PRESENT":
      return { label: "new test", className: "verdict", detail: "not present on base" };
    default:
      return { label: "not compared", className: "verdict", detail: "base comparison unavailable" };
  }
}

export function TestResults({ executed, note, tests }: { executed: boolean; note: string; tests: TestSelection[] }) {
  return (
    <>
      <p className="muted">{note}</p>
      <ul className="tests">
        {tests.map((t) => {
          const v = verdict(t);
          const time = duration(t.durationMs);
          return (
            <li key={t.testIdentifier}>
              <span className={`test-status status-${t.status.toLowerCase()}`}>{t.status.toLowerCase()}</span>{" "}
              <code>{t.testIdentifier}</code>
              {time && <span className="meta duration">{time}</span>}
              {v && (
                <>
                  {" "}
                  <span className={v.className}>{v.label}</span>
                  <span className="meta"> ({v.detail})</span>
                </>
              )}
              {t.reason && t.status !== "PASS" && <div className="meta">{t.reason}</div>}
              {executed && t.logExcerpt && (
                <details className="log">
                  <summary>Build output</summary>
                  <pre>{t.logExcerpt}</pre>
                </details>
              )}
              {t.runnerImageDigest && (
                <div className="meta digest" title={t.runnerImageDigest}>
                  sandbox {t.runnerImageDigest.slice(0, 19)}…
                </div>
              )}
            </li>
          );
        })}
        {tests.length === 0 && <li className="muted">No related test was discovered.</li>}
      </ul>
    </>
  );
}
