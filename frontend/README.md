# frontend

React 19 + TypeScript dashboard: repositories → pull requests → run report (risk components, findings with
evidence and feedback, impact graph, changed symbols, related tests).

```bash
npm ci
npm run dev        # http://localhost:3000, proxies /api to BACKEND_URL (default http://localhost:8080)
npm run lint && npm run typecheck && npm test && npm run build
```

In containers nginx serves the build and proxies only `/api/` to the backend (`infrastructure/nginx.conf`).
The development API token is kept in `sessionStorage`; there is no production login, so do not expose it publicly.
TypeScript is pinned to 6.0.x because `typescript-eslint` 8.x does not support TypeScript 7 yet.
