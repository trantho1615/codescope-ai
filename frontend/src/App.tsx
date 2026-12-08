import { type FormEvent, useState } from "react";
import { token } from "./api";
import { PullRequest, PullRequests, Repositories, RunReport } from "./pages/Pages";
import { Link, useRoute } from "./router";

function TokenGate({ onSet }: { onSet: () => void }) {
  const [value, setValue] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (value.trim()) {
      token.set(value.trim());
      onSet();
    }
  };
  return (
    <form className="card gate" onSubmit={submit}>
      <h2>Development access</h2>
      <p className="muted">
        Enter the local <code>DEV_API_TOKEN</code>. It is kept in this tab's session storage only. This UI has no
        production login and must not be exposed publicly.
      </p>
      <label>
        API token
        <input type="password" value={value} onChange={(e) => setValue(e.target.value)} autoComplete="off" />
      </label>
      <button type="submit">Continue</button>
    </form>
  );
}

export function App() {
  const route = useRoute();
  const [hasToken, setHasToken] = useState(() => token.get() !== null);
  return (
    <div className="app">
      <header className="top">
        <Link to="/" className="brand">CodeScope AI</Link>
        <span className="muted">Evidence-based change impact for Java pull requests</span>
        {hasToken && (
          <button
            className="link"
            onClick={() => {
              token.clear();
              setHasToken(false);
            }}
          >
            Sign out
          </button>
        )}
      </header>
      <main>
        {!hasToken ? (
          <TokenGate onSet={() => setHasToken(true)} />
        ) : route.name === "repositories" ? (
          <Repositories />
        ) : route.name === "pulls" ? (
          <PullRequests repoId={route.repoId} />
        ) : route.name === "pull" ? (
          <PullRequest prId={route.prId} />
        ) : route.name === "run" ? (
          <RunReport runId={route.runId} />
        ) : (
          <p>Page not found. <Link to="/">Go to repositories</Link></p>
        )}
      </main>
    </div>
  );
}
