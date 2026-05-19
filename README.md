# flux-mcp-local

Local MCP server exposing FLUX.2 Klein 4B image generation via a simple OAuth-authenticated HTTP endpoint. Designed for Apple Silicon Macs.

## Requirements

- macOS with Apple Silicon (M1/M2/M3/M4)
- Python 3.11+
- [cloudflared](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/get-started/) for the public HTTPS tunnel
- ~8GB free disk for model weights (downloaded automatically on first run)

## Setup

```bash
cd flux-mcp-local
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Copy and edit the env file:
```bash
cp .env.example .env   # or edit .env directly
```

`.env` values:
```
MCP_SECRET=<your-secret>       # anything — this is the password for the /login form
MCP_BASE_URL=https://your.domain.com
MCP_PORT=8082
```

> The model weights live in mflux's own venv. The path is hardcoded in `server.py` as
> `~/Desktop/mflux-klein`. Change `MFLUX_VENV` at the top of `server.py` if your mflux
> install is elsewhere.

## Test the model locally

Before starting the server, verify the model loads and generates correctly:

```bash
.venv/bin/python test_model.py
```

This downloads the weights (~8GB) on first run, then generates `test_output.png`.

## Running the server

**1. Start the Cloudflare tunnel** (in one terminal):
```bash
cloudflared tunnel run flux   # if you have a named tunnel configured
# or for a quick test:
cloudflared tunnel --url http://localhost:8082
```

**2. Start the MCP server** (in another terminal):
```bash
./start.sh
```

Ctrl-C stops it. The model loads on startup (~30s), then stays resident.

## Connecting from Claude

### claude.ai (web)
Settings → Connectors → Add custom connector → URL: `https://your.domain.com` → Connect

A browser window opens at `/login`. Enter your `MCP_SECRET` to authorize.

### Claude Code (CLI)
```bash
claude mcp add --transport http FLUX-local https://your.domain.com \
  --header "Authorization: Bearer <your-secret>"
```

## The MCP tool

**`generate_image(prompt)`** — generates a 1024×1024 PNG using FLUX.2 Klein 4B (4 inference steps, seed 42). Returns a base64-encoded PNG.

## How auth works

The server implements a minimal OAuth 2.1 Authorization Code flow with PKCE. Instead of a third-party identity provider, the `/authorize` endpoint redirects to a `/login` HTML form where you enter the `MCP_SECRET`. Once submitted, the server issues an auth code that the client exchanges for a Bearer token. All subsequent MCP requests carry `Authorization: Bearer <secret>`.

This means:
- claude.ai gets the standard OAuth "Connect" button UX
- Claude Code can connect directly with `--header "Authorization: Bearer ..."`
- No OAuth infrastructure needed — just a static secret in `.env`

## File structure

```
flux-mcp-local/
├── server.py          # MCP server + OAuth provider + /login form
├── start.sh           # starts server.py in the foreground
├── test_model.py      # smoke test: load model, generate image
├── requirements.txt
├── .env               # MCP_SECRET, MCP_BASE_URL, MCP_PORT
└── .gitignore
```
