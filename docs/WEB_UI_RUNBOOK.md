# Web UI Runbook (Phase 8.1)

## Local

```bash
cd packages/web/frontend
cp .env.example .env.local   # set NEXT_PUBLIC_CONTROL_API_URL
npm install
npm run dev                  # http://localhost:3000
```

Control API must already be running (agent runtime).

## Scripts

- `npm run typecheck`
- `npm run build`
- `npm run lint`

## Auth

Settings page stores bearer token in `localStorage` for development only.
Never commit real tokens. Production identity is Phase 11+.
