<img src="app/static/img/logo.svg" width="56" height="56" alt="Server Manager logo">

# Server Manager Selfhosted

A self-hosted Flask dashboard for managing a fleet of your own servers from
one place: SSH connectivity, disk usage/health, memory, CPU load, uptime,
an in-browser terminal, an OpenAI-powered troubleshooting assistant with
wake-word voice control and a scheduled spoken briefing, and an MCP server
so AI clients (Claude Desktop, Claude Code, etc.) can query your fleet
directly.

## Features

- **Server inventory** — add servers with a name, host/IP, port, username,
  and either a password or an SSH private key. Group/tag them (e.g.
  `production`, `db`, `web`).
- **Encrypted credentials** — passwords and private keys are encrypted at
  rest with a locally-generated Fernet key (`instance/secret.key`). Nothing
  is ever stored in plaintext in the database.
- **Dashboard** — at-a-glance CPU / memory / disk cards for every server,
  colored status dot (online/offline), one-click refresh.
- **Metrics collection over SSH** (via [Paramiko](https://www.paramiko.org/)):
  - Memory usage (`free -m`)
  - Disk usage per mount (`df -h`), plus a best-effort SMART health check
    per block device via `smartctl` (only works if `smartctl` is installed
    and passwordless `sudo` is configured for it — otherwise it's reported
    as unavailable rather than failing the whole check)
  - CPU load average and an estimated load percentage (`/proc/loadavg` + `nproc`)
  - Uptime and OS identification
- **History** — a background scheduler (APScheduler) polls every server on
  an interval and stores a metrics snapshot, so each server's detail page
  shows a recent history table. Old snapshots are pruned automatically.
- **In-browser terminal** — run ad-hoc commands against a server over SSH
  from the web UI, with quick-command shortcuts for `df -h`, `free -m`,
  `uptime`, `mkdir` etc.
- **🤖 AI troubleshooting assistant (OpenAI)** — a per-server chat page that
  sees the server's live metrics and can propose read-only diagnostic
  commands (`df`, `ps`, `journalctl`, `netstat`, ...) to investigate further.
  Nothing runs automatically: you click **Run** or **Skip** on each proposed
  command, the output is fed back to the model, and it continues reasoning
  from there. A separate destructive-command filter (`app/command_safety.py`)
  blocks obviously catastrophic commands (`rm -rf`, `mkfs`, `dd`, `shutdown`,
  `drop database`, ...) regardless of what the model proposes.
- **✨ AI fleet summary** — one button on the dashboard sends every server's
  latest metrics to OpenAI and gets back a short prioritized summary: what's
  offline, what's nearing capacity, and confirmation that the rest is fine.
- **🎙️ Argus — fleet-wide voice assistant** ([`/argus`](app/templates/argus.html)) — a
  spoken, hands-free version of the AI assistant that talks about your whole
  fleet, not just one server:
  - **Wake word** ("hey server" by default, configurable in Settings) —
    enable it and the browser continuously listens (via its free built-in
    speech recognition; Chrome/Edge only) for the phrase. On hearing it, it
    records your next ~6 seconds of speech, transcribes it with OpenAI
    Whisper, and sends it as a chat turn automatically.
  - **Push-to-talk mic button** — same Whisper transcription, on demand,
    also available on the per-server AI Assistant page.
  - **Spoken replies** — responses are read aloud via the browser's
    text-to-speech (toggleable).
  - **Scheduled "wake up call"** — enable a daily briefing time in Settings;
    a background job generates a short spoken fleet-status summary once a
    day at that time. It's delivered (spoken + a desktop notification, if
    granted) the next time the Argus page is open — a closed browser tab
    can't speak on its own, so this isn't a phone alarm, more a "walk up to
    the dashboard and get briefed" feature.
  - Command proposals work the same human-in-the-loop way as the per-server
    assistant, just with the model choosing which server (by id) to target.
- **MCP server** ([`mcp_server.py`](mcp_server.py)) — exposes the same
  inventory/metrics/diagnostics as MCP tools, so Claude Desktop, Claude Code,
  or any other MCP client can inspect your fleet directly, without going
  through the web UI. Shares the same SQLite DB and encryption key as the
  Flask app.
- **Dockerized** — `Dockerfile` (web app, gunicorn) and `Dockerfile.mcp`
  (MCP server, streamable-http transport) plus a `docker-compose.yml` that
  runs both against a shared instance volume.

This targets **Linux/Unix servers with a POSIX shell**. Windows targets
(WinRM) are not supported.

## Setup (local, no Docker)

```bash
cd server-manager
python -m venv venv
venv\Scripts\activate        # on Windows
# source venv/bin/activate   # on macOS/Linux
pip install -r requirements.txt
copy .env.example .env       # or `cp` on macOS/Linux, then edit as needed
python run.py
```

Then open http://127.0.0.1:5000.

On first run, the app creates:
- `instance/servermanager.db` — SQLite database (server inventory + metrics history + settings)
- `instance/secret.key` — the encryption key for stored credentials and the OpenAI API key. **Back this up together with the database** — without it, stored secrets can't be decrypted.

## OpenAI setup

Either:
- Go to **Settings** in the web UI and paste an API key (stored encrypted in the DB), or
- Set `OPENAI_API_KEY` in `.env` (simplest for Docker/headless use).

Without either, the AI Assistant and Fleet Summary features stay visible but
explain they're unconfigured — everything else in the app works normally.

## Voice: wake word + speech-to-text + the wake-up call

All voice features live on the [`/argus`](app/templates/argus.html) page
(and a push-to-talk mic button on each server's AI Assistant page). They
need OpenAI configured (for Whisper transcription and chat) and a browser
with microphone access.

- **Speech-to-text** goes through OpenAI's Whisper API (`app/speech.py`,
  `POST /api/transcribe`) — audio is recorded in the browser via
  `MediaRecorder` and uploaded, not processed locally.
- **Wake-word detection** ("hey server") is handled entirely client-side by
  the browser's free built-in `SpeechRecognition` API, purely to spot the
  trigger phrase — no audio leaves your machine until it's actually heard,
  at which point a real recording starts and goes to Whisper. This only
  works in Chromium-based browsers (Chrome, Edge); the wake-word button
  explains itself as unavailable elsewhere, but the mic and typing still work.
- **Microphone access requires a secure context** — `localhost` is fine, but
  if you deploy the web container to a remote host over plain HTTP, browsers
  will block `getUserMedia` entirely. Put TLS (a reverse proxy, Caddy,
  etc.) in front of it for remote use.
- **The scheduled briefing** is a background APScheduler job
  (`briefing_check` in `app/__init__.py`) that runs every minute, checks
  whether it's the configured time and hasn't already run today, and if so
  calls OpenAI once to generate the briefing text and stores it on the
  `Settings` row. The Argus page polls `/api/briefing/pending` every 60s and
  speaks/shows + acknowledges it when found.
- Running both the `web` and `mcp` Docker services means **two schedulers**
  are checking the briefing condition against the same DB — the same-day
  dedupe check keeps this from double-firing in the common case, but a
  same-minute race between both containers is possible in principle. Low
  stakes for a personal dashboard; disable `METRICS_POLL_ENABLED`-style
  scheduling in one of them if it ever bothers you.

## MCP server

`mcp_server.py` exposes five tools: `list_servers`, `get_server_metrics`,
`test_ssh_connection`, `refresh_server_metrics`, `run_diagnostic_command`
(blocked for destructive commands, same filter as the web assistant). It
reads the same `instance/` database directly — the Flask app doesn't need
to be running.

**For Claude Desktop / Claude Code (stdio transport, the default):**

```json
{
  "mcpServers": {
    "server-manager": {
      "command": "C:/path/to/server-manager/venv/Scripts/python.exe",
      "args": ["C:/path/to/server-manager/mcp_server.py"]
    }
  }
}
```

**As a standalone network server** (e.g. for a remote MCP client):

```bash
MCP_TRANSPORT=streamable-http MCP_PORT=8000 python mcp_server.py
```

which serves MCP over HTTP at `http://<host>:8000/mcp`. This is what the
Docker image (`Dockerfile.mcp`) runs by default.

## Docker

```bash
cd server-manager
copy .env.example .env       # or `cp` on macOS/Linux — edit in real secrets first
docker compose up -d --build
```

This builds and starts two containers sharing one named volume
(`instance_data`) for the database and encryption key:

| Service | Image | Port | Transport |
|---|---|---|---|
| `web` | `Dockerfile` (gunicorn, 1 worker) | `5000` | HTTP |
| `mcp` | `Dockerfile.mcp` | `8000` | MCP streamable-http at `/mcp` |

Notes:
- The web image runs a **single gunicorn worker on purpose** — the
  background metrics scheduler starts once per process, so extra workers
  would poll every server redundantly and race on SQLite writes. If you
  need more request concurrency, disable `METRICS_POLL_ENABLED` and run
  polling as a separate process instead.
- `docker-compose.yml` force-sets `MCP_TRANSPORT=streamable-http` on the
  `mcp` service regardless of what's in `.env` — `.env`'s default is
  `stdio`, which is correct for Claude Desktop spawning the script locally,
  but would make the containerized server exit immediately on an unattached
  stdin (it did, during testing, hence the explicit override).
- SQLite across two containers on one volume works fine at the write volume
  a personal dashboard produces; it's not built for heavy concurrent load.
- Both images were built and the full stack (web + mcp) was run and smoke
  tested end-to-end (HTTP 200s from the dashboard, a real MCP `initialize`
  handshake against the `mcp` service) before this was handed off.

## Configuration

All settings are environment variables (see `.env.example`):

| Variable | Default | Purpose |
|---|---|---|
| `FLASK_SECRET_KEY` | dev value | Flask session signing key — set a real random value |
| `SSH_CONNECT_TIMEOUT` | 8 | Seconds to wait for an SSH connection |
| `SSH_COMMAND_TIMEOUT` | 15 | Seconds to wait for a remote command to finish |
| `METRICS_POLL_ENABLED` | true | Enable the background polling scheduler |
| `METRICS_POLL_INTERVAL_MINUTES` | 5 | How often to poll all servers |
| `METRICS_RETENTION_DAYS` | 14 | How long metric history is kept |
| `OPENAI_API_KEY` | — | Optional; Settings page in the UI is the alternative |
| `OPENAI_MODEL` | gpt-4o-mini | Model used for chat + fleet summary |
| `OPENAI_WHISPER_MODEL` | whisper-1 | Model used for speech-to-text; Settings page is the alternative |
| `MCP_TRANSPORT` | stdio | `stdio` for Claude Desktop/Code, `streamable-http` for network use |

Wake word, briefing on/off, and briefing time are configured from the
**Settings** page only (stored in the DB, not env vars) since they're
per-user preferences you're likely to tweak from the UI.

## Security notes

- **This app has no login of its own.** Anyone who can reach the Flask
  process (or the MCP server) can trigger SSH connections and, for the
  terminal/AI-assistant/`run_diagnostic_command` paths, run commands on
  your servers — even though credentials themselves stay encrypted in the
  DB. Both `run.py` (bare-metal) and the Docker image bind to all
  interfaces only when you tell them to; keep them off public networks
  unless you put real auth (or a reverse proxy with auth) in front.
- Prefer **SSH key auth** over passwords where possible.
- The in-browser terminal executes whatever you type on the remote host
  with no extra confirmation step — treat it like a real shell.
- The AI assistant and MCP's `run_diagnostic_command` both refuse commands
  matching a destructive-command safety filter (`app/command_safety.py`),
  but that filter is a blunt regex blocklist, not a sandbox — don't point
  the assistant at servers you wouldn't want an LLM poking at.
- The AI features only send OpenAI what's relevant to the question you
  asked: server metadata, its latest metrics, and (with your per-command
  approval) diagnostic command output. Nothing is sent unless you use those
  features.
- SMART health checks require `smartctl` on the target and either running
  as root or a passwordless `sudo smartctl` rule; otherwise disk health
  will show as "unavailable" rather than blocking the rest of the metrics.
- Argus (the voice assistant) can target **any** server in your inventory
  when proposing a command, not just one you navigated to — the same
  destructive-command filter and per-command human approval apply, but
  it's worth knowing the blast radius is fleet-wide, not single-server.
- Audio you record (mic button or wake word) is sent to OpenAI for
  transcription, same as any other AI feature here — don't use voice
  input for anything you wouldn't otherwise type into the chat.

## Project structure

```
server-manager/
  app/
    __init__.py          # app factory + scheduler wiring
    extensions.py         # db, scheduler singletons
    models.py              # Server, MetricSnapshot, Settings
    crypto_utils.py       # Fernet encrypt/decrypt for stored secrets
    ssh_manager.py         # Paramiko connection + metric collection
    metrics_service.py    # shared polling logic (web API, scheduler, MCP)
    command_safety.py     # destructive-command blocklist for AI/MCP tool calls
    migrations.py           # tiny ALTER-TABLE runner for columns added after first release
    ai_client.py            # OpenAI client from Settings/env
    ai_assistant.py        # chat + fleet-summary + Argus prompts and tool-call handling
    speech.py                # Whisper transcription (app/speech.py)
    routes/
      dashboard.py         # "/"
      servers.py            # CRUD + connection test
      api.py                  # JSON refresh/poll/fleet-summary/transcribe/briefing endpoints
      terminal.py            # in-browser SSH terminal
      ai.py                    # per-server AI assistant chat + tool execution
      argus.py                # fleet-wide voice assistant chat + tool execution
      settings.py              # OpenAI/voice/briefing settings
    templates/
    static/
      js/voice.js            # shared mic recording (Whisper) + wake-word listener
  mcp_server.py          # MCP server (stdio or streamable-http)
  config.py
  run.py
  requirements.txt
  Dockerfile              # web app image
  Dockerfile.mcp         # MCP server image
  docker-compose.yml
  .dockerignore
  instance/               # SQLite DB + encryption key (gitignored)
```
