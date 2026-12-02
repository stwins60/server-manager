"""Metric-polling logic shared by the web API, the background scheduler, and
the MCP server. Deliberately has no dependency on an active Flask request
(only an app context, for the DB session) so it can be called from anywhere.
"""
from datetime import datetime

from app.extensions import db
from app.models import MetricSnapshot
from app.ssh_manager import SSHConnectionError, collect_metrics


def poll_server(server, ssh_command_timeout=15, connect_timeout=8):
    """Collect metrics for one server and persist a snapshot. Requires an
    active Flask app context (for the DB session)."""
    try:
        data = collect_metrics(
            server,
            ssh_command_timeout=ssh_command_timeout,
            connect_timeout=connect_timeout,
        )
        server.last_status = "online"
        server.last_error = None
    except SSHConnectionError as exc:
        data = {"status": "error", "error_message": str(exc)}
        server.last_status = "offline"
        server.last_error = str(exc)

    server.last_checked_at = datetime.utcnow()
    snapshot = MetricSnapshot(server_id=server.id, **data)
    db.session.add(snapshot)
    db.session.commit()
    return snapshot
