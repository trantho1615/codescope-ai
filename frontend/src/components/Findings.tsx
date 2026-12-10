import { useState } from "react";
import { api, type Finding } from "../api";
import { SeverityText } from "./common";

const DECISIONS = ["TRUE_POSITIVE", "FALSE_POSITIVE", "NEEDS_REVIEW"] as const;

function FindingCard({ finding, onFeedback }: { finding: Finding; onFeedback: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const send = async (decision: string) => {
    setBusy(true);
    setError(null);
    try {
      await api.feedback(finding.id, decision);
      onFeedback();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <article className="card finding">
      <header>
        <SeverityText severity={finding.severity} />
        <h4>{finding.title}</h4>
      </header>
      <p className="meta">
        <span className={`verify verify-${finding.verificationStatus.toLowerCase()}`}>{finding.verificationStatus}</span>
        {" · "}confidence {finding.confidenceLabel} · source {finding.source}
        {finding.ruleId && <> · rule {finding.ruleId}</>}
        {finding.filePath && (
          <>
            {" · "}
            <code>
              {finding.filePath}
              {finding.lineStart ? `:${finding.lineStart}` : ""}
            </code>
          </>
        )}
      </p>
      <p className="description">{finding.description}</p>
      <details>
        <summary>Evidence ({finding.evidence.length})</summary>
        {finding.evidence.map((e, i) => (
          <div key={i} className="evidence">
            <strong>{e.evidenceType}</strong> <code>{e.sourceRef}</code>
            <pre>{JSON.stringify(e.payload, null, 2)}</pre>
          </div>
        ))}
      </details>
      <footer>
        <span className="muted">
          Feedback: {finding.latestFeedback ?? "none"} ({finding.feedbackCount})
        </span>
        {DECISIONS.map((d) => (
          <button key={d} disabled={busy} onClick={() => send(d)} className={finding.latestFeedback === d ? "active" : ""}>
            {d.replace("_", " ").toLowerCase()}
          </button>
        ))}
        {error && <span className="error">{error}</span>}
      </footer>
    </article>
  );
}

export function Findings({ findings, onFeedback }: { findings: Finding[]; onFeedback: () => void }) {
  if (findings.length === 0) return <p className="muted">No findings.</p>;
  return (
    <div className="stack">
      {findings.map((f) => (
        <FindingCard key={f.id} finding={f} onFeedback={onFeedback} />
      ))}
    </div>
  );
}
