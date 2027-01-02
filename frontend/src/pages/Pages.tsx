import { useState } from "react";
import { api } from "../api";
import { Findings } from "../components/Findings";
import { ImpactGraph } from "../components/ImpactGraph";
import { TestResults } from "../components/TestResults";
import {
  Loadable, LoadMore, RiskComponents, RiskScore, RunStatusText, shortSha, useAsync, usePages,
} from "../components/common";
import { Link, navigate } from "../router";

export function Repositories() {
  const state = usePages((page) => api.repositories(page), "all");
  return (
    <section>
      <h2>Repositories</h2>
      <Loadable state={state}>
        {(page) =>
          page.items.length === 0 ? (
            <p className="muted">No allowlisted repository has sent a webhook yet.</p>
          ) : (
            <>
              <table>
                <thead>
                  <tr><th>Repository</th><th>Default branch</th><th className="num">Pull requests</th></tr>
                </thead>
                <tbody>
                  {page.items.map((r) => (
                    <tr key={r.id}>
                      <td><Link to={`/repos/${r.id}`}>{r.fullName}</Link></td>
                      <td>{r.defaultBranch}</td>
                      <td className="num">{r.pullRequests}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <LoadMore shown={page.items.length} total={page.total} noun="repositories" onClick={state.loadMore} />
            </>
          )
        }
      </Loadable>
    </section>
  );
}

export function PullRequests({ repoId }: { repoId: string }) {
  const state = usePages((page) => api.pulls(repoId, page), repoId);
  return (
    <section>
      <p><Link to="/">← Repositories</Link></p>
      <h2>Pull requests</h2>
      <Loadable state={state}>
        {(page) => (
          <>
            <table>
              <thead>
                <tr><th className="num">#</th><th>Title</th><th>Head</th><th>Latest run</th><th>Risk</th></tr>
              </thead>
              <tbody>
                {page.items.map((pr) => (
                  <tr key={pr.id}>
                    <td className="num">{pr.number}</td>
                    <td><Link to={`/pulls/${pr.id}`}>{pr.title}</Link></td>
                    <td><code>{shortSha(pr.headSha)}</code></td>
                    <td>{pr.latestRun ? <RunStatusText status={pr.latestRun.status} /> : "—"}</td>
                    <td>{pr.latestRun ? <RiskScore score={pr.latestRun.riskScore} level={pr.latestRun.riskLevel} /> : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <LoadMore shown={page.items.length} total={page.total} noun="pull requests" onClick={state.loadMore} />
          </>
        )}
      </Loadable>
    </section>
  );
}

export function PullRequest({ prId }: { prId: string }) {
  const state = useAsync(() => api.pull(prId), prId);
  const [message, setMessage] = useState<string | null>(null);
  const reanalyze = async () => {
    try {
      const result = await api.reanalyze(prId);
      setMessage(`${result.outcome}`);
      navigate(`/runs/${result.runId}`);
    } catch (e) {
      setMessage((e as Error).message);
    }
  };
  return (
    <Loadable state={state}>
      {(pr) => (
        <section>
          <p><Link to={`/repos/${pr.repositoryId}`}>← {pr.repository}</Link></p>
          <h2>#{pr.number} {pr.title}</h2>
          <p className="meta">
            base <code>{shortSha(pr.baseSha)}</code> → head <code>{shortSha(pr.headSha)}</code>{" "}
            <button onClick={reanalyze}>Analyze current head</button> {message && <span className="muted">{message}</span>}
          </p>
          <h3>Runs (newest first)</h3>
          <table>
            <thead>
              <tr><th>Run</th><th>Head</th><th>Status</th><th>Risk</th><th className="num">Attempt</th><th>Created</th></tr>
            </thead>
            <tbody>
              {pr.runs.map((run) => (
                <tr key={run.id}>
                  <td><Link to={`/runs/${run.id}`}>{run.id.slice(0, 8)}</Link>{run.id === pr.latestRunId && " (latest)"}</td>
                  <td><code>{shortSha(run.headSha)}</code></td>
                  <td><RunStatusText status={run.status} /></td>
                  <td><RiskScore score={run.riskScore} level={run.riskLevel} /></td>
                  <td className="num">{run.attempt}</td>
                  <td>{new Date(run.createdAt).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </Loadable>
  );
}

export function RunReport({ runId }: { runId: string }) {
  const run = useAsync(() => api.run(runId), runId);
  const changes = useAsync(() => api.changes(runId), runId);
  const impact = useAsync(() => api.impact(runId), runId);
  const findings = usePages((page) => api.findings(runId, page), runId);
  const tests = useAsync(() => api.tests(runId), runId);
  const mergeBase = run.data?.summary?.mergeBaseSha as string | undefined;
  return (
    <Loadable state={run}>
      {(r) => (
        <section>
          <p><Link to={`/pulls/${r.pullRequestId}`}>← {r.repository} #{r.prNumber}</Link></p>
          <div className="run-header">
            <div>
              <h2>Analysis run <code>{r.id.slice(0, 8)}</code></h2>
              <p className="meta">
                <RunStatusText status={r.status} /> {r.executionMode} · attempt {r.attempt} · base{" "}
                <code>{shortSha(r.baseSha)}</code> → head <code>{shortSha(r.headSha)}</code>
                {mergeBase && mergeBase !== r.baseSha && (
                  <span> · branched off at <code>{shortSha(mergeBase)}</code>, which the change is compared with</span>
                )}
                {!r.latest && <span className="warn"> · historical run (a newer run exists)</span>}
              </p>
              {r.errorCode && <p className="error">Error: {r.errorCode}</p>}
            </div>
            <RiskScore score={r.risk?.score ?? null} level={r.risk?.level ?? null} size="lg" />
          </div>
          {(r.status === "QUEUED" || r.status === "RUNNING") && (
            <p className="muted">
              Analysis in progress. <button onClick={run.reload}>Refresh</button>
            </p>
          )}
          {r.risk && <RiskComponents risk={r.risk} />}
          <p className="limitations">{r.limitations}</p>
          {r.warnings && r.warnings.length > 0 && <p className="warn">Warnings: {r.warnings.join(", ")}</p>}

          <h3>Findings</h3>
          <Loadable state={findings}>
            {(page) => (
              <>
                <Findings findings={page.items} onFeedback={findings.reload} />
                <LoadMore shown={page.items.length} total={page.total} noun="findings" onClick={findings.loadMore} />
              </>
            )}
          </Loadable>

          <h3>Potential impact</h3>
          <Loadable state={impact}>{(graph) => <ImpactGraph nodes={graph.nodes} edges={graph.edges} />}</Loadable>

          <h3>Changed symbols</h3>
          <Loadable state={changes}>
            {(data) => (
              <table>
                <thead>
                  <tr><th>Change</th><th>Symbol</th><th>File</th><th>Resolution</th></tr>
                </thead>
                <tbody>
                  {data.items.map((c, i) => (
                    <tr key={i}>
                      <td>{c.changeType}</td>
                      <td><code>{c.symbolKey ?? "—"}</code></td>
                      <td><code>{c.filePath}{c.startLine ? `:${c.startLine}` : ""}</code></td>
                      <td>{c.resolutionStatus}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Loadable>

          <h3>Related tests</h3>
          <Loadable state={tests}>{(data) => <TestResults {...data} />}</Loadable>
        </section>
      )}
    </Loadable>
  );
}
