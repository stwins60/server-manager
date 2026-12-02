from flask import Blueprint, jsonify, render_template, request

from app import ai_assistant
from app.command_safety import is_destructive
from app.models import Server
from app.ssh_manager import SSHConnectionError
from app.ssh_manager import get_client as ssh_get_client
from app.ssh_manager import run_command as ssh_run_command

bp = Blueprint("ai", __name__, url_prefix="/ai")


@bp.route("/<int:server_id>")
def chat_page(server_id):
    server = Server.query.get_or_404(server_id)
    return render_template("ai_chat.html", server=server)


@bp.route("/<int:server_id>/chat", methods=["POST"])
def chat(server_id):
    server = Server.query.get_or_404(server_id)
    payload = request.get_json(silent=True) or {}
    messages = payload.get("messages", [])

    latest = server.latest_snapshot()
    latest_dict = latest.to_dict() if latest else None

    result = ai_assistant.chat(server, latest_dict, messages)
    return jsonify(result)


@bp.route("/<int:server_id>/run-tool", methods=["POST"])
def run_tool(server_id):
    """Execute a command the assistant proposed, ONLY after the human clicked
    Run in the UI. Still gated by the destructive-command safety filter."""
    server = Server.query.get_or_404(server_id)
    payload = request.get_json(silent=True) or {}
    command = (payload.get("command") or "").strip()
    tool_call_id = payload.get("tool_call_id")

    if not command or not tool_call_id:
        return jsonify({"error": "command and tool_call_id are required"}), 400

    if is_destructive(command):
        return jsonify({
            "tool_call_id": tool_call_id,
            "output": "[blocked] This command matched a destructive-command safety filter and was not executed.",
            "exit_code": None,
            "blocked": True,
        })

    try:
        client = ssh_get_client(server)
        try:
            out, err, code = ssh_run_command(client, command)
        finally:
            client.close()
        output = out if out.strip() else (err or "(no output)")
        return jsonify({"tool_call_id": tool_call_id, "output": output[:6000], "exit_code": code, "blocked": False})
    except SSHConnectionError as exc:
        return jsonify({
            "tool_call_id": tool_call_id,
            "output": f"[connection error] {exc}",
            "exit_code": None,
            "blocked": False,
        })
