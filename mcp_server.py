"""MCP (Model Context Protocol) server exposing Server Manager's inventory
and SSH diagnostics as tools, so any MCP-compatible client (Claude Desktop,
Claude Code, etc.) can inspect and query your servers directly -- no web UI
needed.

It talks directly to the same SQLite database and encryption key used by
the Flask app (instance/servermanager.db, instance/secret.key); the Flask
app does not need to be running for this to work.

Run directly (stdio transport, for Claude Desktop / Claude Code):
    python mcp_server.py

Run as a network server (streamable-http transport, e.g. in Docker):
    MCP_TRANSPORT=streamable-http MCP_PORT=8000 python mcp_server.py

Example Claude Desktop config entry (claude_desktop_config.json):
    {
      "mcpServers": {
        "server-manager": {
          "command": "C:/path/to/server-manager/venv/Scripts/python.exe",
          "args": ["C:/path/to/server-manager/mcp_server.py"]
        }
      }
    }
"""
import json
import os

from dotenv import load_dotenv

load_dotenv()

from mcp.server.mcpserver import MCPServer  # noqa: E402

from app import create_app  # noqa: E402
from app.command_safety import is_destructive  # noqa: E402
from app.metrics_service import poll_server as _poll_server  # noqa: E402
from app.models import Server  # noqa: E402
from app.ssh_manager import SSHConnectionError  # noqa: E402
from app.ssh_manager import get_client as _get_ssh_client  # noqa: E402
from app.ssh_manager import run_command as _run_command  # noqa: E402
from app.ssh_manager import test_connection as _test_connection  # noqa: E402

mcp = MCPServer(
    name="server-manager",
    instructions=(
        "Tools for inspecting and diagnosing a personal fleet of servers managed by the "
        "Server Manager Flask app. Metrics tools are read-only. run_diagnostic_command runs "
        "a shell command over SSH but refuses anything matching a destructive-command "
        "safety filter (rm -rf, mkfs, dd, shutdown, drop database, etc.) -- use it only for "
        "read-only diagnostics like df, free, ps, journalctl, netstat."
    ),
)

flask_app = create_app()


@mcp.tool()
def list_servers() -> str:
    """List every server in the inventory with its connection info, last known status, and latest metrics summary."""
    with flask_app.app_context():
        servers = Server.query.order_by(Server.group, Server.name).all()
        return json.dumps([s.to_dict() for s in servers], indent=2)


@mcp.tool()
def get_server_metrics(server_id: int, history_limit: int = 10) -> str:
    """Get the latest metrics snapshot plus recent history for one server, by its numeric id (see list_servers)."""
    with flask_app.app_context():
        server = Server.query.get(server_id)
        if not server:
            return json.dumps({"error": f"No server with id {server_id}"})
        history = [s.to_dict() for s in server.snapshots.limit(history_limit).all()]
        return json.dumps({"server": server.to_dict(), "history": history}, indent=2)


@mcp.tool()
def test_ssh_connection(server_id: int) -> str:
    """Attempt an SSH connection to a server without running any commands. Returns success/failure and latency in ms."""
    with flask_app.app_context():
        server = Server.query.get(server_id)
        if not server:
            return json.dumps({"error": f"No server with id {server_id}"})
        ok, message, latency = _test_connection(server)
        return json.dumps({"ok": ok, "message": message, "latency_ms": latency})


@mcp.tool()
def refresh_server_metrics(server_id: int) -> str:
    """Connect to a server over SSH right now and collect a fresh metrics snapshot (CPU load, memory, disk usage, uptime, best-effort SMART health). Persists the snapshot to history."""
    with flask_app.app_context():
        server = Server.query.get(server_id)
        if not server:
            return json.dumps({"error": f"No server with id {server_id}"})
        snapshot = _poll_server(
            server,
            ssh_command_timeout=flask_app.config["SSH_COMMAND_TIMEOUT"],
            connect_timeout=flask_app.config["SSH_CONNECT_TIMEOUT"],
        )
        return json.dumps(snapshot.to_dict(), indent=2)


@mcp.tool()
def run_diagnostic_command(server_id: int, command: str) -> str:
    """Run a READ-ONLY diagnostic shell command on a server over SSH (e.g. df -h, free -m, uptime, ps aux, journalctl -n 50, netstat -tulpn). Destructive commands (rm -rf, mkfs, dd, shutdown, reboot, drop database, etc.) are blocked by a safety filter and will not execute."""
    if is_destructive(command):
        return json.dumps({
            "blocked": True,
            "message": "This command matched a destructive-command safety filter and was not executed.",
        })

    with flask_app.app_context():
        server = Server.query.get(server_id)
        if not server:
            return json.dumps({"error": f"No server with id {server_id}"})
        try:
            client = _get_ssh_client(server)
            try:
                out, err, code = _run_command(client, command)
            finally:
                client.close()
            return json.dumps({"stdout": out[:6000], "stderr": err[:2000], "exit_code": code})
        except SSHConnectionError as exc:
            return json.dumps({"error": str(exc)})


if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run(transport="stdio")
    else:
        mcp.run(
            transport=transport,
            host=os.environ.get("MCP_HOST", "0.0.0.0"),
            port=int(os.environ.get("MCP_PORT", 8000)),
        )
