# Universal AI SQL — web app

React + TypeScript + Vite. See the [root README](../README.md) for running the full stack.

```bash
cp .env.example .env
npm install
npm run dev      # http://localhost:5173
npm run build    # type-check + production build
npm run lint
```

| Env var | Meaning |
|---|---|
| `VITE_API_URL` | Backend base URL for development (`http://localhost:8000`). Empty = same origin, as in the production image where nginx proxies `/api`. |

Layout: `src/api/` (typed client, TanStack Query hooks, WebSocket streaming), `src/pages/`,
`src/components/` (result view, charts, step timeline), `src/workspace/` (active workspace + role).

Production image: `docker build -t universal-ai-sql-web .` serves the bundle with nginx on
port 8080 and proxies `/api` (including the query WebSocket) to `backend:8000`. See `nginx.conf`.
