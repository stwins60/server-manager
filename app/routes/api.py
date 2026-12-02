from flask import Blueprint, current_app, jsonify, request

from app import ai_assistant
from app.extensions import db
from app.metrics_service import poll_server as _poll_server
from app.models import Server, Settings
from app.speech import TranscriptionError, transcribe_audio

bp = Blueprint("api", __name__, url_prefix="/api")


@bp.route("/servers")
def servers():
    return jsonify([s.to_dict() for s in Server.query.all()])


@bp.route("/servers/<int:server_id>/refresh", methods=["POST"])
def refresh(server_id):
    server = Server.query.get_or_404(server_id)
    snapshot = poll_server(server)
    return jsonify(snapshot.to_dict())


@bp.route("/servers/poll-all", methods=["POST"])
def poll_all():
    results = []
    for server in Server.query.all():
        snap = poll_server(server)
        results.append({"server_id": server.id, "status": snap.status})
    return jsonify(results)


@bp.route("/fleet-summary", methods=["POST"])
def fleet_summary():
    servers_data = [s.to_dict() for s in Server.query.all()]
    summary = ai_assistant.fleet_summary(servers_data)
    return jsonify({"summary": summary})


@bp.route("/transcribe", methods=["POST"])
def transcribe():
    """Speech-to-text: accepts an uploaded audio blob (multipart field
    'audio') and returns its transcription via OpenAI Whisper."""
    if "audio" not in request.files:
        return jsonify({"error": "No audio file uploaded"}), 400
    audio = request.files["audio"]
    if not audio.filename and not audio.mimetype:
        return jsonify({"error": "Empty audio upload"}), 400
    try:
        text = transcribe_audio(audio)
        return jsonify({"text": text})
    except TranscriptionError as exc:
        return jsonify({"error": str(exc)}), 502


@bp.route("/briefing/pending")
def briefing_pending():
    """Polled by the browser (Argus page) to see if the scheduled 'wake up
    call' briefing has fired and hasn't been spoken yet."""
    settings = Settings.get()
    if settings.briefing_enabled and settings.last_briefing_text and not settings.last_briefing_delivered:
        return jsonify({
            "pending": True,
            "text": settings.last_briefing_text,
            "generated_at": settings.last_briefing_at.isoformat() if settings.last_briefing_at else None,
        })
    return jsonify({"pending": False})


@bp.route("/briefing/ack", methods=["POST"])
def briefing_ack():
    """Called once the browser has actually spoken/shown the briefing, so it
    doesn't get delivered again on the next poll or in another tab."""
    settings = Settings.get()
    settings.last_briefing_delivered = True
    db.session.commit()
    return jsonify({"ok": True})


def poll_server(server):
    """Collect metrics for one server and persist a snapshot. Safe to call
    from a request handler or from the background scheduler."""
    app = current_app._get_current_object()
    return _poll_server(
        server,
        ssh_command_timeout=app.config["SSH_COMMAND_TIMEOUT"],
        connect_timeout=app.config["SSH_CONNECT_TIMEOUT"],
    )
