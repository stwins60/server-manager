from flask import Blueprint, jsonify, render_template, request

from app.models import Server
from app.ssh_manager import SSHConnectionError, get_client, run_command

bp = Blueprint("terminal", __name__, url_prefix="/terminal")


@bp.route("/<int:server_id>")
def terminal(server_id):
    server = Server.query.get_or_404(server_id)
    return render_template("terminal.html", server=server)


@bp.route("/<int:server_id>/run", methods=["POST"])
def run(server_id):
    server = Server.query.get_or_404(server_id)
    payload = request.get_json(silent=True) or {}
    command = payload.get("command", "").strip()
    if not command:
        return jsonify({"error": "No command supplied"}), 400
    try:
        client = get_client(server)
        try:
            out, err, code = run_command(client, command)
        finally:
            client.close()
        return jsonify({"stdout": out, "stderr": err, "exit_code": code})
    except SSHConnectionError as exc:
        return jsonify({"error": str(exc)}), 502
