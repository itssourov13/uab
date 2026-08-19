# Packaging & deployment (Phase 4.3)

## Local install

```bash
pip install -e .
uab start
```

## Optional API token

```bash
export UAB_API_TOKEN=your-secret
# or set server.api_token in config/default.yaml
```

## Browser modes

- **managed** (default): Playwright persistent profile under `~/.uab/browser_data`
- **existing**: set `browser.mode: existing` and `browser.cdp_url` (Chrome `--remote-debugging-port=9222`)

## Docker (optional)

```bash
docker compose build
docker compose up
```

Runtime semantics of the OpenAI-compatible API are unchanged by packaging.
The autonomous runtime is **not** included in this package.
