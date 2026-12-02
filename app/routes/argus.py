from flask import Blueprint, jsonify, render_template, request

from app import ai_assistant
from app.command_safety import is_destructive
from app.models import Server, Settings
from app.ssh_manager import SSHConnectionError
from app.ssh_manager import get_client as ssh_get_client
from app.ssh_manager import run_command as ssh_run_command

bp = Blueprint("argus", __name__, url_prefix="/argus")


@bp.route("/")
def page():
    settings = Settings.get()
    return render_template("argus.html", wake_word=settings.wake_word or "hey server")


@bp.route("/chat", methods=["POST"])
def chat():
    payload = request.get_json(silent=True) or {}
    messages = payload.get("messages", [])

    servers_data = [s.to_dict() for s in Server.query.all()]
    result = ai_assistant.fleet_chat(servers_data, messages)
    return jsonify(result)


@bp.route("/run-tool", methods=["POST"])
def run_tool():
    payload = request.get_json(silent=True) or {}
    command = (payload.get("command") or "").strip()
    tool_call_id = payload.get("tool_call_id")
    server_id = payload.get("server_id")

    if not command or not tool_call_id or not server_id:
        return jsonify({"error": "command, tool_call_id, and server_id are required"}), 400

    server = Server.query.get(server_id)
    if not server:
        return jsonify({
            "tool_call_id": tool_call_id,
            "output": f"[error] No server with id {server_id}",
            "exit_code": None,
            "blocked": False,
        })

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
